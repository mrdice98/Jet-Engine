"""JET ENGINE security module.

Input validation, sanitization, secret redaction, and security policies.
"""

from __future__ import annotations

import html
import json
import logging
import re
import sqlite3
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any, Callable, Optional
from pathlib import Path

from ..telemetry import trace_event, get_logger


logger = get_logger(__name__)


class SecurityPolicy(Enum):
    """Security policy levels."""

    PERMISSIVE = "permissive"
    BALANCED = "balanced"
    STRICT = "strict"


@dataclass
class ValidationRule:
    """Validation rule for input."""

    name: str
    pattern: Optional[str] = None
    min_length: Optional[int] = None
    max_length: Optional[int] = None
    allowed_chars: Optional[str] = None
    forbidden_patterns: list[str] = field(default_factory=list)
    custom_validator: Optional[Callable[[str], bool]] = None
    error_message: str = "Validation failed"


class InputValidator:
    """Validates and sanitizes input."""

    def __init__(self, policy: SecurityPolicy = SecurityPolicy.BALANCED):
        self.policy = policy
        self._rules: dict[str, ValidationRule] = {}
        self._setup_default_rules()

    def _setup_default_rules(self) -> None:
        """Setup default validation rules based on policy."""
        if self.policy == SecurityPolicy.STRICT:
            self.add_rule(ValidationRule(
                name="no_sql_injection",
                forbidden_patterns=[
                    r"(?i)(union|select|insert|update|delete|drop|alter|create)\s",
                    r"(?i)(or|and)\s+1\s*=\s*1",
                    r";\s*(--|#|/\*)",
                ],
                error_message="Potential SQL injection detected",
            ))
            self.add_rule(ValidationRule(
                name="no_script_injection",
                forbidden_patterns=[
                    r"<script[^>]*>",
                    r"javascript:",
                    r"on\w+\s*=",
                ],
                error_message="Potential script injection detected",
            ))
            self.add_rule(ValidationRule(
                name="no_path_traversal",
                forbidden_patterns=[
                    r"\.\./",
                    r"\.\.\\",
                ],
                error_message="Path traversal attempt detected",
            ))
            self.add_rule(ValidationRule(
                name="no_command_injection",
                forbidden_patterns=[
                    r"[;&|`$()]",
                    r"\$\(",
                    r"`.*`",
                ],
                error_message="Potential command injection detected",
            ))

    def add_rule(self, rule: ValidationRule) -> None:
        """Add a validation rule."""
        self._rules[rule.name] = rule

    def remove_rule(self, name: str) -> bool:
        """Remove a validation rule."""
        if name in self._rules:
            del self._rules[name]
            return True
        return False

    def validate(self, value: str, field_name: str = "input") -> list[str]:
        """Validate a value against all rules."""
        errors = []
        for rule in self._rules.values():
            if not self._check_rule(value, rule):
                errors.append(f"{field_name}: {rule.error_message}")
                trace_event("security.validation_failed", field=field_name, rule=rule.name)
        return errors

    def _check_rule(self, value: str, rule: ValidationRule) -> bool:
        """Check a single rule."""
        if rule.min_length is not None and len(value) < rule.min_length:
            return False
        if rule.max_length is not None and len(value) > rule.max_length:
            return False
        if rule.allowed_chars is not None:
            if not all(c in rule.allowed_chars for c in value):
                return False
        if rule.pattern is not None:
            if not re.match(rule.pattern, value):
                return False
        for pattern in rule.forbidden_patterns:
            if re.search(pattern, value):
                return False
        if rule.custom_validator is not None:
            if not rule.custom_validator(value):
                return False
        return True

    def sanitize(self, value: str, mode: str = "html") -> str:
        """Sanitize a value."""
        if mode == "html":
            return html.escape(value)
        elif mode == "sql":
            # Basic SQL escaping
            return value.replace("'", "''").replace("\\", "\\\\")
        elif mode == "shell":
            # Basic shell escaping
            return re.sub(r'([&;|`$()<>])', r'\\\1', value)
        elif mode == "url":
            from urllib.parse import quote
            return quote(value, safe="")
        return value


class ContentFilter:
    """Filters content for safety."""

    def __init__(self):
        self._patterns: list[tuple[re.Pattern, str]] = []
        self._setup_default_filters()

    def _setup_default_filters(self) -> None:
        """Setup default content filters."""
        # PII patterns
        self.add_filter(r"\b\d{3}-\d{2}-\d{4}\b", "SSN")
        self.add_filter(r"\b\d{4}[\s-]?\d{4}[\s-]?\d{4}[\s-]?\d{4}\b", "Credit Card")
        self.add_filter(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Z|a-z]{2,}\b", "Email")
        self.add_filter(r"\b(?:\+?1[-.\s]?)?\(?[0-9]{3}\)?[-.\s]?[0-9]{3}[-.\s]?[0-9]{4}\b", "Phone")

    def add_filter(self, pattern: str, label: str) -> None:
        """Add a content filter."""
        self._patterns.append((re.compile(pattern), label))

    def filter(self, text: str, replacement: str = "[REDACTED]") -> tuple[str, list[str]]:
        """Filter sensitive content from text."""
        detected = []
        result = text
        for pattern, label in self._patterns:
            matches = pattern.findall(text)
            if matches:
                detected.append(label)
                result = pattern.sub(replacement, result)
        return result, detected

    def detect(self, text: str) -> list[str]:
        """Detect sensitive content without filtering."""
        detected = []
        for pattern, label in self._patterns:
            if pattern.search(text):
                detected.append(label)
        return detected


class RateLimiter:
    """Simple rate limiter for API calls."""

    def __init__(self, max_requests: int = 100, window_seconds: int = 60):
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._requests: dict[str, list[float]] = {}

    def check_rate_limit(self, key: str) -> tuple[bool, int]:
        """Check if request is within rate limit."""
        import time
        now = time.time()
        window_start = now - self.window_seconds

        if key not in self._requests:
            self._requests[key] = []

        # Clean old requests
        self._requests[key] = [t for t in self._requests[key] if t > window_start]

        if len(self._requests[key]) >= self.max_requests:
            return False, len(self._requests[key])

        self._requests[key].append(now)
        return True, len(self._requests[key])

    def reset(self, key: str) -> None:
        """Reset rate limit for a key."""
        if key in self._requests:
            del self._requests[key]


# Global instances
_default_validator = InputValidator(SecurityPolicy.BALANCED)
_content_filter = ContentFilter()
_rate_limiter = RateLimiter()


def validate_input(value: str, field_name: str = "input", policy: SecurityPolicy = SecurityPolicy.BALANCED) -> list[str]:
    """Validate input with specified policy."""
    if policy != SecurityPolicy.BALANCED:
        validator = InputValidator(policy)
        return validator.validate(value, field_name)
    return _default_validator.validate(value, field_name)


def sanitize_input(value: str, mode: str = "html") -> str:
    """Sanitize input."""
    return _default_validator.sanitize(value, mode)


def filter_content(text: str) -> tuple[str, list[str]]:
    """Filter sensitive content."""
    return _content_filter.filter(text)


def detect_sensitive_content(text: str) -> list[str]:
    """Detect sensitive content."""
    return _content_filter.detect(text)


def check_rate_limit(key: str, max_requests: int = 100, window_seconds: int = 60) -> tuple[bool, int]:
    """Check rate limit."""
    global _rate_limiter
    if _rate_limiter.max_requests != max_requests or _rate_limiter.window_seconds != window_seconds:
        _rate_limiter = RateLimiter(max_requests, window_seconds)
    return _rate_limiter.check_rate_limit(key)


__all__ = [
    "SecurityPolicy",
    "ValidationRule",
    "InputValidator",
    "ContentFilter",
    "RateLimiter",
    "validate_input",
    "sanitize_input",
    "filter_content",
    "detect_sensitive_content",
    "check_rate_limit",
    "SecretRedactor",
    "AuditLogger",
    "AuditEvent",
    "get_redactor",
    "get_audit_logger",
]


# =============================================================================
# Secret Redaction
# =============================================================================

class SecretRedactor:
    """Redacts secrets from logs, errors, API responses, and telemetry."""
    
    def __init__(self):
        self._patterns: list[tuple[re.Pattern, str]] = []
        self._custom_patterns: list[tuple[re.Pattern, str]] = []
        self._setup_default_patterns()
    
    def _setup_default_patterns(self) -> None:
        """Setup default secret patterns."""
        # API keys with explicit labels
        self._patterns.append((re.compile(r'(?i)(api[_-]?key|apikey)\s*[:=]\s*["\']?([a-zA-Z0-9_\-]{16,})["\']?'), "API_KEY"))
        self._patterns.append((re.compile(r'(?i)(secret[_-]?key|secretkey)\s*[:=]\s*["\']?([a-zA-Z0-9_\-]{16,})["\']?'), "SECRET_KEY"))
        self._patterns.append((re.compile(r'(?i)(access[_-]?token|accesstoken)\s*[:=]\s*["\']?([a-zA-Z0-9_\-]{16,})["\']?'), "ACCESS_TOKEN"))
        
        # Bearer tokens
        self._patterns.append((re.compile(r'(?i)bearer\s+([a-zA-Z0-9_\-\.]{16,})'), "BEARER_TOKEN"))
        
        # Database URLs
        self._patterns.append((re.compile(r'(?i)(postgres(?:ql)?|mysql|mongodb|redis)://([^:\s]+):([^@\s]+)@'), "DB_CREDENTIALS"))
        
        # AWS keys
        self._patterns.append((re.compile(r'(?i)(aws[_-]?access[_-]?key|aws[_-]?secret[_-]?key)\s*[:=]\s*["\']?([A-Z0-9]{16,})["\']?'), "AWS_KEY"))
        
        # Generic password/secret patterns
        self._patterns.append((re.compile(r'(?i)(password|passwd|pwd)\s*[:=]\s*["\']?([^\s"\']{8,})["\']?'), "PASSWORD"))
        self._patterns.append((re.compile(r'(?i)(secret|token)\s*[:=]\s*["\']?([a-zA-Z0-9_\-\.]{16,})["\']?'), "SECRET"))
        
        # OpenAI-style keys (sk-...)
        self._patterns.append((re.compile(r'\bsk-[a-zA-Z0-9_\-]{16,}\b'), "OPENAI_KEY"))
        
        # Anthropic-style keys (sk-ant-...)
        self._patterns.append((re.compile(r'\bsk-ant-[a-zA-Z0-9_\-]{16,}\b'), "ANTHROPIC_KEY"))
        
        # Google API keys (AIza...)
        self._patterns.append((re.compile(r'\bAIza[a-zA-Z0-9_\-]{20,}\b'), "GOOGLE_KEY"))
        
        # Private keys
        self._patterns.append((re.compile(r'-----BEGIN (RSA |EC |OPENSSH )?PRIVATE KEY-----'), "PRIVATE_KEY"))
        
        # JWT tokens
        self._patterns.append((re.compile(r'eyJ[a-zA-Z0-9_\-]+\.eyJ[a-zA-Z0-9_\-]+\.[a-zA-Z0-9_\-]+'), "JWT_TOKEN"))
        
        # Credit cards (already in ContentFilter but adding here too)
        self._patterns.append((re.compile(r'\b\d{4}[\s-]?\d{4}[\s-]?\d{4}[\s-]?\d{4}\b'), "CREDIT_CARD"))
        
        # SSN
        self._patterns.append((re.compile(r'\b\d{3}-\d{2}-\d{4}\b'), "SSN"))
    
    def add_pattern(self, pattern: str, label: str) -> None:
        """Add a custom secret pattern."""
        self._custom_patterns.append((re.compile(pattern), label))
    
    def redact(self, text: str, replacement: str = "[REDACTED]") -> tuple[str, list[str]]:
        """Redact secrets from text."""
        detected = []
        result = text
        
        # Check default patterns
        for pattern, label in self._patterns:
            matches = pattern.findall(text)
            if matches:
                detected.append(label)
                result = pattern.sub(lambda m: replacement, result)
        
        # Check custom patterns
        for pattern, label in self._custom_patterns:
            matches = pattern.findall(text)
            if matches:
                detected.append(label)
                result = pattern.sub(lambda m: replacement, result)
        
        return result, detected
    
    def redact_dict(self, data: dict, replacement: str = "[REDACTED]") -> tuple[dict, list[str]]:
        """Redact secrets from a dictionary recursively."""
        detected = []
        result = {}
        
        for key, value in data.items():
            # Check if key itself looks like a secret
            key_lower = key.lower()
            is_secret_key = any(k in key_lower for k in ['key', 'secret', 'token', 'password', 'credential', 'auth'])
            
            if isinstance(value, str):
                redacted, found = self.redact(value, replacement)
                if found:
                    detected.extend(found)
                if is_secret_key and not found:
                    # Redact entire value if key suggests it's a secret
                    redacted = replacement
                    detected.append(key.upper())
                result[key] = redacted
            elif isinstance(value, dict):
                redacted_dict, found = self.redact_dict(value, replacement)
                detected.extend(found)
                result[key] = redacted_dict
            elif isinstance(value, list):
                redacted_list = []
                for item in value:
                    if isinstance(item, str):
                        redacted, found = self.redact(item, replacement)
                        detected.extend(found)
                        redacted_list.append(redacted)
                    elif isinstance(item, dict):
                        redacted_dict, found = self.redact_dict(item, replacement)
                        detected.extend(found)
                        redacted_list.append(redacted_dict)
                    else:
                        redacted_list.append(item)
                result[key] = redacted_list
            else:
                result[key] = value
        
        return result, detected
    
    def redact_json(self, json_str: str, replacement: str = "[REDACTED]") -> tuple[str, list[str]]:
        """Redact secrets from JSON string."""
        try:
            data = json.loads(json_str)
            redacted, detected = self.redact_dict(data, replacement)
            return json.dumps(redacted), detected
        except json.JSONDecodeError:
            # If not valid JSON, treat as plain text
            return self.redact(json_str, replacement)


# Global redactor instance
_redactor: Optional[SecretRedactor] = None


def get_redactor() -> SecretRedactor:
    """Get the global secret redactor."""
    global _redactor
    if _redactor is None:
        _redactor = SecretRedactor()
    return _redactor


def set_redactor(redactor: SecretRedactor) -> None:
    """Set the global secret redactor (for testing)."""
    global _redactor
    _redactor = redactor


def redact_secrets(text: str) -> str:
    """Convenience function to redact secrets from text."""
    return get_redactor().redact(text)[0]


def redact_dict(data: dict) -> dict:
    """Convenience function to redact secrets from dict."""
    return get_redactor().redact_dict(data)[0]


# =============================================================================
# Audit Logging
# =============================================================================

@dataclass
class AuditEvent:
    """Represents an audit event."""
    event_type: str
    timestamp: float
    actor: str  # API key name, agent ID, system, etc.
    action: str
    resource: str
    outcome: str  # success, failure, denied
    details: dict = field(default_factory=dict)
    metadata: dict = field(default_factory=dict)
    session_id: Optional[str] = None
    request_id: Optional[str] = None


class AuditLogger:
    """Persistent audit event logger with SQLite backend."""
    
    def __init__(self, db_path: str = "audit.db"):
        self.db_path = db_path
        self._lock = threading.Lock()
        self._init_db()
    
    def _init_db(self) -> None:
        """Initialize the audit database."""
        with self._lock:
            conn = sqlite3.connect(self.db_path)
            try:
                conn.execute("""
                    CREATE TABLE IF NOT EXISTS audit_events (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        event_type TEXT NOT NULL,
                        timestamp REAL NOT NULL,
                        actor TEXT NOT NULL,
                        action TEXT NOT NULL,
                        resource TEXT NOT NULL,
                        outcome TEXT NOT NULL,
                        details TEXT,
                        metadata TEXT,
                        session_id TEXT,
                        request_id TEXT
                    )
                """)
                conn.execute("""
                    CREATE INDEX IF NOT EXISTS idx_audit_timestamp ON audit_events(timestamp)
                """)
                conn.execute("""
                    CREATE INDEX IF NOT EXISTS idx_audit_actor ON audit_events(actor)
                """)
                conn.execute("""
                    CREATE INDEX IF NOT EXISTS idx_audit_event_type ON audit_events(event_type)
                """)
                conn.execute("""
                    CREATE INDEX IF NOT EXISTS idx_audit_outcome ON audit_events(outcome)
                """)
                conn.commit()
            finally:
                conn.close()
    
    def log(self, event: AuditEvent) -> None:
        """Log an audit event."""
        with self._lock:
            conn = sqlite3.connect(self.db_path)
            try:
                conn.execute("""
                    INSERT INTO audit_events 
                    (event_type, timestamp, actor, action, resource, outcome, details, metadata, session_id, request_id)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    event.event_type,
                    event.timestamp,
                    event.actor,
                    event.action,
                    event.resource,
                    event.outcome,
                    json.dumps(event.details),
                    json.dumps(event.metadata),
                    event.session_id,
                    event.request_id,
                ))
                conn.commit()
            finally:
                conn.close()
        
        # Also log to standard logger (redacted)
        redacted_details = get_redactor().redact_dict(event.details)[0]
        logger.info(
            f"AUDIT: {event.event_type} | {event.actor} | {event.action} | {event.resource} | {event.outcome}",
            extra={
                "audit_event_type": event.event_type,
                "audit_actor": event.actor,
                "audit_action": event.action,
                "audit_resource": event.resource,
                "audit_outcome": event.outcome,
                "audit_details": redacted_details,
                "audit_session_id": event.session_id,
                "audit_request_id": event.request_id,
            }
        )
        trace_event("audit.logged", event_type=event.event_type, actor=event.actor, outcome=event.outcome)
    
    def log_event(
        self,
        event_type: str,
        actor: str,
        action: str,
        resource: str,
        outcome: str,
        details: Optional[dict] = None,
        metadata: Optional[dict] = None,
        session_id: Optional[str] = None,
        request_id: Optional[str] = None,
    ) -> None:
        """Convenience method to log an audit event."""
        event = AuditEvent(
            event_type=event_type,
            timestamp=time.time(),
            actor=actor,
            action=action,
            resource=resource,
            outcome=outcome,
            details=details or {},
            metadata=metadata or {},
            session_id=session_id,
            request_id=request_id,
        )
        self.log(event)
    
    def query(
        self,
        event_type: Optional[str] = None,
        actor: Optional[str] = None,
        outcome: Optional[str] = None,
        start_time: Optional[float] = None,
        end_time: Optional[float] = None,
        limit: int = 100,
    ) -> list[AuditEvent]:
        """Query audit events."""
        with self._lock:
            conn = sqlite3.connect(self.db_path)
            conn.row_factory = sqlite3.Row
            try:
                query = "SELECT * FROM audit_events WHERE 1=1"
                params = []
                
                if event_type:
                    query += " AND event_type = ?"
                    params.append(event_type)
                if actor:
                    query += " AND actor = ?"
                    params.append(actor)
                if outcome:
                    query += " AND outcome = ?"
                    params.append(outcome)
                if start_time:
                    query += " AND timestamp >= ?"
                    params.append(start_time)
                if end_time:
                    query += " AND timestamp <= ?"
                    params.append(end_time)
                
                query += " ORDER BY timestamp DESC LIMIT ?"
                params.append(limit)
                
                cursor = conn.execute(query, params)
                rows = cursor.fetchall()
                
                events = []
                for row in rows:
                    events.append(AuditEvent(
                        event_type=row["event_type"],
                        timestamp=row["timestamp"],
                        actor=row["actor"],
                        action=row["action"],
                        resource=row["resource"],
                        outcome=row["outcome"],
                        details=json.loads(row["details"]) if row["details"] else {},
                        metadata=json.loads(row["metadata"]) if row["metadata"] else {},
                        session_id=row["session_id"],
                        request_id=row["request_id"],
                    ))
                return events
            finally:
                conn.close()
    
    def get_stats(self) -> dict:
        """Get audit log statistics."""
        with self._lock:
            conn = sqlite3.connect(self.db_path)
            try:
                cursor = conn.execute("SELECT COUNT(*) as total FROM audit_events")
                total = cursor.fetchone()[0]
                
                cursor = conn.execute("""
                    SELECT outcome, COUNT(*) as count 
                    FROM audit_events 
                    GROUP BY outcome
                """)
                outcomes = {row[0]: row[1] for row in cursor.fetchall()}
                
                cursor = conn.execute("""
                    SELECT event_type, COUNT(*) as count 
                    FROM audit_events 
                    GROUP BY event_type 
                    ORDER BY count DESC 
                    LIMIT 10
                """)
                top_events = {row[0]: row[1] for row in cursor.fetchall()}
                
                return {
                    "total_events": total,
                    "outcomes": outcomes,
                    "top_event_types": top_events,
                }
            finally:
                conn.close()


# Global audit logger instance
_audit_logger: Optional[AuditLogger] = None


def get_audit_logger(db_path: Optional[str] = None) -> AuditLogger:
    """Get the global audit logger."""
    global _audit_logger
    if _audit_logger is None:
        path = db_path or "audit.db"
        _audit_logger = AuditLogger(path)
    return _audit_logger


def set_audit_logger(logger: AuditLogger) -> None:
    """Set the global audit logger (for testing)."""
    global _audit_logger
    _audit_logger = logger


def log_audit_event(
    event_type: str,
    actor: str,
    action: str,
    resource: str,
    outcome: str,
    details: Optional[dict] = None,
    metadata: Optional[dict] = None,
    session_id: Optional[str] = None,
    request_id: Optional[str] = None,
) -> None:
    """Convenience function to log an audit event."""
    get_audit_logger().log_event(
        event_type=event_type,
        actor=actor,
        action=action,
        resource=resource,
        outcome=outcome,
        details=details,
        metadata=metadata,
        session_id=session_id,
        request_id=request_id,
    )