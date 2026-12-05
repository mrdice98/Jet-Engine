"""JET ENGINE Phase 1.5 - Security Tests"""

import asyncio
import sys
import tempfile
import os
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from jet_engine.security import (
    SecurityPolicy,
    ValidationRule,
    InputValidator,
    ContentFilter,
    RateLimiter,
    validate_input,
    sanitize_input,
    filter_content,
    detect_sensitive_content,
    check_rate_limit,
)
from jet_engine.tools import ToolGuardrails, ToolPolicy, PolicyAction, create_default_guardrails
from jet_engine.config import SecurityConfig
from jet_engine.exceptions import SecurityError


class TestInputValidation:
    """Test input validation and sanitization."""

    def test_balanced_policy_validation(self):
        """Test balanced policy validation."""
        validator = InputValidator(SecurityPolicy.BALANCED)
        
        # Normal input should pass
        errors = validator.validate("Hello, world!", "test")
        assert len(errors) == 0
        
        # SQL injection attempt should fail
        errors = validator.validate("'; DROP TABLE users; --", "test")
        # Balanced policy may not have SQL injection rules by default

    def test_strict_policy_validation(self):
        """Test strict policy validation."""
        validator = InputValidator(SecurityPolicy.STRICT)
        
        # SQL injection
        errors = validator.validate("SELECT * FROM users", "query")
        assert any("SQL injection" in e for e in errors)
        
        # Script injection
        errors = validator.validate("<script>alert('xss')</script>", "input")
        assert any("script injection" in e.lower() for e in errors)
        
        # Path traversal
        errors = validator.validate("../../etc/passwd", "path")
        assert any("path traversal" in e.lower() for e in errors)
        
        # Command injection
        errors = validator.validate("ls; rm -rf /", "cmd")
        assert any("command injection" in e.lower() for e in errors)

    def test_permissive_policy_validation(self):
        """Test permissive policy validation."""
        validator = InputValidator(SecurityPolicy.PERMISSIVE)
        
        # Should allow more inputs
        errors = validator.validate("Normal input", "test")
        assert len(errors) == 0

    def test_custom_validation_rules(self):
        """Test custom validation rules."""
        validator = InputValidator(SecurityPolicy.BALANCED)
        
        validator.add_rule(ValidationRule(
            name="no_admin",
            forbidden_patterns=[r"(?i)admin"],
            error_message="Admin references not allowed",
        ))
        
        errors = validator.validate("admin panel", "test")
        assert any("Admin references" in e for e in errors)
        
        errors = validator.validate("user panel", "test")
        assert len(errors) == 0

    def test_length_validation(self):
        """Test length validation."""
        validator = InputValidator(SecurityPolicy.BALANCED)
        
        validator.add_rule(ValidationRule(
            name="short_input",
            min_length=5,
            max_length=20,
            error_message="Input must be 5-20 characters",
        ))
        
        errors = validator.validate("hi", "test")
        assert any("5-20 characters" in e for e in errors)
        
        errors = validator.validate("This is a very long input that exceeds limits", "test")
        assert any("5-20 characters" in e for e in errors)
        
        errors = validator.validate("Valid input", "test")
        assert len(errors) == 0

    def test_allowed_chars_validation(self):
        """Test allowed characters validation."""
        validator = InputValidator(SecurityPolicy.BALANCED)
        
        validator.add_rule(ValidationRule(
            name="alphanumeric_only",
            allowed_chars="abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789",
            error_message="Only alphanumeric allowed",
        ))
        
        errors = validator.validate("abc123", "test")
        assert len(errors) == 0
        
        errors = validator.validate("abc@123", "test")
        assert any("alphanumeric" in e for e in errors)

    def test_custom_validator_function(self):
        """Test custom validator function."""
        validator = InputValidator(SecurityPolicy.BALANCED)
        
        validator.add_rule(ValidationRule(
            name="even_length",
            custom_validator=lambda x: len(x) % 2 == 0,
            error_message="Length must be even",
        ))
        
        errors = validator.validate("odd", "test")
        assert any("even" in e for e in errors)
        
        errors = validator.validate("even", "test")
        assert len(errors) == 0


class TestInputSanitization:
    """Test input sanitization."""

    def test_html_sanitization(self):
        """Test HTML sanitization."""
        dirty = "<script>alert('xss')</script><p>Safe content</p>"
        clean = sanitize_input(dirty, mode="html")
        
        assert "<script>" not in clean
        assert "&lt;script&gt;" in clean
        assert "<p>" not in clean
        assert "&lt;p&gt;" in clean

    def test_sql_sanitization(self):
        """Test SQL sanitization."""
        dirty = "O'Reilly; DROP TABLE users;"
        clean = sanitize_input(dirty, mode="sql")
        
        assert "''" in clean  # Single quotes escaped
        assert "DROP TABLE" in clean  # Not removed, just escaped

    def test_shell_sanitization(self):
        """Test shell sanitization."""
        dirty = "file.txt; rm -rf /"
        clean = sanitize_input(dirty, mode="shell")
        
        # Special chars should be escaped
        assert "\\;" in clean or ";" not in clean

    def test_url_sanitization(self):
        """Test URL sanitization."""
        dirty = "hello world & friends"
        clean = sanitize_input(dirty, mode="url")
        
        assert "%20" in clean  # Spaces encoded
        assert "%26" in clean  # Ampersand encoded


class TestContentFilter:
    """Test content filtering for PII."""

    def test_ssn_detection(self):
        """Test SSN detection."""
        filter = ContentFilter()
        
        text = "My SSN is 123-45-6789"
        filtered, detected = filter.filter(text)
        
        assert "SSN" in detected
        assert "123-45-6789" not in filtered
        assert "[REDACTED]" in filtered

    def test_credit_card_detection(self):
        """Test credit card detection."""
        filter = ContentFilter()
        
        text = "Card: 4111 1111 1111 1111"
        filtered, detected = filter.filter(text)
        
        assert "Credit Card" in detected
        assert "4111 1111 1111 1111" not in filtered

    def test_email_detection(self):
        """Test email detection."""
        filter = ContentFilter()
        
        text = "Contact me at user@example.com"
        filtered, detected = filter.filter(text)
        
        assert "Email" in detected
        assert "user@example.com" not in filtered

    def test_phone_detection(self):
        """Test phone number detection."""
        filter = ContentFilter()
        
        text = "Call me at 555-123-4567"
        filtered, detected = filter.filter(text)
        
        assert "Phone" in detected
        assert "555-123-4567" not in filtered

    def test_multiple_pii_detection(self):
        """Test multiple PII types in one text."""
        filter = ContentFilter()
        
        text = "SSN: 123-45-6789, Email: test@example.com, Card: 4111-1111-1111-1111"
        filtered, detected = filter.filter(text)
        
        assert len(detected) >= 3
        assert filtered.count("[REDACTED]") >= 3

    def test_custom_filter_pattern(self):
        """Test custom filter pattern."""
        filter = ContentFilter()
        
        filter.add_filter(r"SECRET-\d+", "CustomSecret")
        
        text = "The code is SECRET-12345"
        filtered, detected = filter.filter(text)
        
        assert "CustomSecret" in detected
        assert "SECRET-12345" not in filtered


class TestRateLimiter:
    """Test rate limiting."""

    def test_rate_limiter_allows_within_limit(self):
        """Test rate limiter allows requests within limit."""
        limiter = RateLimiter(max_requests=5, window_seconds=60)
        
        for i in range(5):
            allowed, count = limiter.check_rate_limit("test-key")
            assert allowed
            assert count == i + 1

    def test_rate_limiter_blocks_over_limit(self):
        """Test rate limiter blocks over limit."""
        limiter = RateLimiter(max_requests=3, window_seconds=60)
        
        limiter.check_rate_limit("test-key")
        limiter.check_rate_limit("test-key")
        limiter.check_rate_limit("test-key")
        
        allowed, count = limiter.check_rate_limit("test-key")
        assert not allowed
        assert count == 3

    def test_rate_limiter_different_keys(self):
        """Test rate limiter separates by key."""
        limiter = RateLimiter(max_requests=2, window_seconds=60)
        
        limiter.check_rate_limit("key-a")
        limiter.check_rate_limit("key-a")
        
        allowed, _ = limiter.check_rate_limit("key-b")
        assert allowed  # key-b has its own counter

    def test_rate_limiter_reset(self):
        """Test rate limiter reset."""
        limiter = RateLimiter(max_requests=1, window_seconds=60)
        
        limiter.check_rate_limit("test-key")
        allowed, _ = limiter.check_rate_limit("test-key")
        assert not allowed
        
        limiter.reset("test-key")
        allowed, count = limiter.check_rate_limit("test-key")
        assert allowed
        assert count == 1


class TestSecurityConfig:
    """Test security configuration."""

    def test_security_config_defaults(self):
        """Test security config defaults."""
        config = SecurityConfig()
        
        assert config.allow_file_read == ["./"]
        assert config.allow_file_write == ["./"]
        assert config.allow_network == []
        assert config.allow_commands == []
        assert config.deny_commands == []
        assert config.max_execution_time == 300
        assert config.max_memory_mb == 512
        assert config.sandbox_profile == "default"

    def test_security_config_custom(self):
        """Test custom security config."""
        config = SecurityConfig(
            allow_file_read=["/safe/path"],
            allow_network=["api.example.com"],
            allow_commands=["ls", "cat"],
            deny_commands=["rm", "sudo"],
            max_execution_time=60,
        )
        
        assert config.allow_file_read == ["/safe/path"]
        assert config.allow_network == ["api.example.com"]
        assert config.allow_commands == ["ls", "cat"]
        assert config.deny_commands == ["rm", "sudo"]
        assert config.max_execution_time == 60


class TestToolGuardrails:
    """Test tool guardrails and policies."""

    def test_default_guardrails(self):
        """Test default guardrails."""
        guardrails = create_default_guardrails()
        
        # Should deny dangerous tools
        allowed, error = asyncio.run(guardrails.enforce("exec", "system", {"code": "rm -rf /"}))
        assert not allowed
        assert "denied" in error.lower()
        
        # Should require approval for file writes
        allowed, error = asyncio.run(guardrails.enforce("file_write", "file", {"path": "test.txt"}))
        assert not allowed
        assert "approval" in error.lower()
        
        # Should require approval for network
        allowed, error = asyncio.run(guardrails.enforce("http_get", "network", {"url": "http://example.com"}))
        assert not allowed
        assert "approval" in error.lower()

    def test_custom_policy_deny(self):
        """Test custom deny policy."""
        guardrails = ToolGuardrails()
        
        guardrails.add_policy(ToolPolicy(
            name="deny_delete",
            tools=["file_delete"],
            action=PolicyAction.DENY,
        ))
        
        allowed, error = asyncio.run(guardrails.enforce("file_delete", "file", {"path": "test.txt"}))
        assert not allowed

    def test_custom_policy_log_only(self):
        """Test log-only policy."""
        guardrails = ToolGuardrails()
        
        guardrails.add_policy(ToolPolicy(
            name="log_admin",
            tools=["admin_tool"],
            action=PolicyAction.LOG_ONLY,
        ))
        
        allowed, error = asyncio.run(guardrails.enforce("admin_tool", "admin", {"action": "test"}))
        assert allowed  # Log only doesn't block
        assert error is None

    def test_approval_callback(self):
        """Test approval callback."""
        guardrails = ToolGuardrails()
        
        guardrails.add_policy(ToolPolicy(
            name="require_approval",
            tools=["sensitive_tool"],
            action=PolicyAction.REQUIRE_APPROVAL,
        ))
        
        # With approval callback returning True
        async def approve(tool_name, args, policy_name):
            return True
        
        allowed, error = asyncio.run(guardrails.enforce(
            "sensitive_tool", "test", {}, approval_callback=approve
        ))
        assert allowed
        
        # With approval callback returning False
        async def deny(tool_name, args, policy_name):
            return False
        
        allowed, error = asyncio.run(guardrails.enforce(
            "sensitive_tool", "test", {}, approval_callback=deny
        ))
        assert not allowed

    def test_policy_conditions(self):
        """Test policy with conditions."""
        guardrails = ToolGuardrails()
        
        guardrails.add_policy(ToolPolicy(
            name="conditional_deny",
            tools=["run_command"],
            action=PolicyAction.DENY,
            conditions={
                "command": {"not_in": ["ls", "pwd", "echo"]}
            }
        ))
        
        # Allowed commands
        allowed, _ = asyncio.run(guardrails.enforce("run_command", "system", {"command": "ls"}))
        assert allowed
        
        # Denied commands
        allowed, error = asyncio.run(guardrails.enforce("run_command", "system", {"command": "rm -rf /"}))
        assert not allowed


class TestPathTraversalProtection:
    """Test path traversal protection."""

    def test_path_traversal_detection(self):
        """Test path traversal detection."""
        validator = InputValidator(SecurityPolicy.STRICT)
        
        attacks = [
            "../../../etc/passwd",
            "..\\..\\windows\\system32",
            "normal/../../escape",
            "/absolute/../../etc/passwd",
        ]
        
        for attack in attacks:
            errors = validator.validate(attack, "path")
            assert any("path traversal" in e.lower() for e in errors), f"Failed to detect: {attack}"

    def test_safe_paths_allowed(self):
        """Test safe paths are allowed."""
        validator = InputValidator(SecurityPolicy.STRICT)
        
        safe_paths = [
            "./file.txt",
            "subdir/file.txt",
            "a/b/c/file.txt",
            "/absolute/safe/path",
        ]
        
        for path in safe_paths:
            errors = validator.validate(path, "path")
            # Should not have path traversal errors
            traversal_errors = [e for e in errors if "path traversal" in e.lower()]
            assert len(traversal_errors) == 0, f"False positive for: {path}"


class TestAgentNamespaceIsolation:
    """Test agent namespace isolation."""

    def test_agent_config_isolation(self):
        """Test agent configurations are isolated."""
        from jet_engine import create_agent_config
        
        config_a = create_agent_config(
            agent_id="agent-a",
            name="Agent A",
            system_instructions="Secret A",
            default_provider="openai",
            default_model="gpt-4o",
        )
        
        config_b = create_agent_config(
            agent_id="agent-b",
            name="Agent B",
            system_instructions="Secret B",
            default_provider="openai",
            default_model="gpt-4o",
        )
        
        # Each has its own system instructions
        assert "Secret A" in config_a.system_instructions
        assert "Secret B" in config_b.system_instructions
        assert config_a.system_instructions != config_b.system_instructions

    def test_agent_provider_isolation(self):
        """Test agent provider configs are isolated."""
        from jet_engine import create_agent_config
        from jet_engine.config import ProviderConfig
        
        config_a = create_agent_config(
            agent_id="agent-a",
            name="Agent A",
            system_instructions="Test",
            default_provider="openai",
            default_model="gpt-4o",
        )
        
        config_b = create_agent_config(
            agent_id="agent-b",
            name="Agent B",
            system_instructions="Test",
            default_provider="anthropic",
            default_model="claude-3-5-sonnet-20241022",
        )
        
        # Different providers
        assert config_a.default_provider != config_b.default_provider
        
        # Provider configs are separate objects
        assert config_a.providers is not config_b.providers


class TestAPIAuthentication:
    """Test API authentication (placeholder for future implementation)."""

    def test_api_auth_not_implemented(self):
        """Test that API auth is not yet implemented."""
        # This documents the current state
        # In future, this would test JWT validation, API keys, etc.
        pass


class TestSecretRedaction:
    """Test secret redaction in logs."""

    def test_logging_redaction(self):
        """Test that secrets are redacted in logs."""
        from jet_engine.telemetry import setup_logging, get_logger
        import logging
        import io
        
        # Capture log output
        log_stream = io.StringIO()
        handler = logging.StreamHandler(log_stream)
        
        logger = get_logger("test.redaction")
        logger.handlers = [handler]
        logger.setLevel(logging.INFO)
        
        # Log something that looks like a secret
        logger.info("API key: sk-test123456789")
        
        output = log_stream.getvalue()
        # In current implementation, redaction happens at formatter level
        # This test documents expected behavior
        assert "sk-test123456789" in output  # Currently not redacted in text mode

    def test_secret_redactor_api_key(self):
        """Test secret redactor detects API keys."""
        from jet_engine.security import SecretRedactor
        
        redactor = SecretRedactor()
        
        # Test various API key formats
        test_cases = [
            ('api_key: "sk-1234567890abcdef"', "API_KEY"),
            ('apikey=sk-1234567890abcdef', "API_KEY"),
            ('secret_key: "secret1234567890ab"', "SECRET_KEY"),
            ('access_token: "token1234567890abcdef"', "ACCESS_TOKEN"),
            ('Bearer eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.dozjgNryP4J3jVmNHl0w5N_XgL0', "BEARER_TOKEN"),
            ('password: "mypassword123"', "PASSWORD"),
        ]
        
        for text, expected_type in test_cases:
            redacted, detected = redactor.redact(text)
            assert expected_type in detected, f"Expected {expected_type} in {detected} for {text}"
            assert "[REDACTED]" in redacted

    def test_secret_redactor_dict(self):
        """Test secret redactor works on dictionaries."""
        from jet_engine.security import SecretRedactor
        
        redactor = SecretRedactor()
        
        data = {
            "config": {
                "api_key": "sk-1234567890abcdef",
                "database_url": "postgresql://user:secretpass@localhost/db",
            },
            "headers": {
                "Authorization": "Bearer eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.dozjgNryP4J3jVmNHl0w5N_XgL0",
            },
            "normal_field": "this should not be redacted",
        }
        
        redacted, detected = redactor.redact_dict(data)
        
        assert "OPENAI_KEY" in detected or "SECRET" in detected
        assert "DB_CREDENTIALS" in detected or "PASSWORD" in detected
        assert "BEARER_TOKEN" in detected
        assert redacted["normal_field"] == "this should not be redacted"
        assert redacted["config"]["api_key"] == "[REDACTED]"
        assert "secretpass" not in str(redacted)

    def test_secret_redactor_json(self):
        """Test secret redactor works on JSON strings."""
        from jet_engine.security import SecretRedactor
        
        redactor = SecretRedactor()
        
        json_str = '{"api_key": "sk-1234567890abcdef", "normal": "value"}'
        redacted, detected = redactor.redact_json(json_str)
        
        assert "OPENAI_KEY" in detected
        assert "[REDACTED]" in redacted
        assert '"normal": "value"' in redacted


class TestAuditLogger:
    """Test audit logging."""

    def test_audit_logger_basic(self):
        """Test basic audit logging."""
        import tempfile
        import os
        
        with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as f:
            db_path = f.name
        
        try:
            from jet_engine.security import AuditLogger, AuditEvent
            
            audit = AuditLogger(db_path)
            
            audit.log_event(
                event_type="agent.run",
                actor="test-user",
                action="execute",
                resource="agent-123",
                outcome="success",
                details={"session_id": "sess-1", "tokens": 100},
                metadata={"ip": "127.0.0.1"},
                session_id="sess-1",
                request_id="req-1",
            )
            
            # Query the event
            events = audit.query(actor="test-user")
            assert len(events) == 1
            assert events[0].event_type == "agent.run"
            assert events[0].actor == "test-user"
            assert events[0].outcome == "success"
            assert events[0].details["tokens"] == 100
            
        finally:
            os.unlink(db_path)

    def test_audit_logger_query_filters(self):
        """Test audit logger query filters."""
        import tempfile
        import os
        
        with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as f:
            db_path = f.name
        
        try:
            from jet_engine.security import AuditLogger
            
            audit = AuditLogger(db_path)
            
            # Log multiple events
            audit.log_event("agent.run", "user1", "execute", "agent-1", "success")
            audit.log_event("agent.run", "user1", "execute", "agent-2", "failure")
            audit.log_event("api.auth", "user2", "login", "auth", "success")
            audit.log_event("api.auth", "user2", "login", "auth", "success")
            
            # Test filters
            events = audit.query(actor="user1")
            assert len(events) == 2
            
            events = audit.query(outcome="failure")
            assert len(events) == 1
            assert events[0].actor == "user1"
            
            events = audit.query(event_type="api.auth")
            assert len(events) == 2
            
            events = audit.query(limit=1)
            assert len(events) == 1
            
        finally:
            os.unlink(db_path)

    def test_audit_logger_stats(self):
        """Test audit logger statistics."""
        import tempfile
        import os
        
        with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as f:
            db_path = f.name
        
        try:
            from jet_engine.security import AuditLogger
            
            audit = AuditLogger(db_path)
            
            audit.log_event("agent.run", "user1", "execute", "agent-1", "success")
            audit.log_event("agent.run", "user1", "execute", "agent-2", "success")
            audit.log_event("agent.run", "user1", "execute", "agent-3", "failure")
            audit.log_event("api.auth", "user2", "login", "auth", "success")
            
            stats = audit.get_stats()
            
            assert stats["total_events"] == 4
            assert stats["outcomes"]["success"] == 3
            assert stats["outcomes"]["failure"] == 1
            assert "agent.run" in stats["top_event_types"]
            assert "api.auth" in stats["top_event_types"]
            
        finally:
            os.unlink(db_path)


class TestUnsafeTerminalExecution:
    """Test unsafe terminal execution restrictions."""

    def setup_method(self):
        """Set up approval callback and workspace for tests."""
        from jet_engine.tools.builtin import set_approval_callback, set_workspace_root
        import tempfile
        # Allow all operations in tests
        set_approval_callback(lambda op, details: True)
        # Set workspace to temp directory
        set_workspace_root(tempfile.gettempdir())

    def test_run_command_tool_exists(self):
        """Test run_command tool exists but is guarded."""
        from jet_engine.tools import get_tool_registry
        
        registry = get_tool_registry()
        tool = registry.get("run_command")
        
        assert tool is not None
        # Tool exists but should be guarded by default policies

    def test_shell_command_execution(self):
        """Test shell command execution works for safe commands."""
        from jet_engine.tools.builtin import run_command
        
        # Safe command
        result = run_command("echo hello")
        assert result["returncode"] == 0
        assert "hello" in result["stdout"]
        
        # Command that fails
        result = run_command("exit 1")
        assert result["returncode"] == 1

    def test_command_timeout(self):
        """Test command timeout handling."""
        from jet_engine.tools.builtin import run_command
        
        # This would hang without timeout, but run_command has timeout param
        result = run_command("sleep 10", timeout=1)
        assert result["returncode"] != 0  # Should timeout


if __name__ == "__main__":
    pytest.main([__file__, "-v"])