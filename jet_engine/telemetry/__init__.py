"""JET ENGINE telemetry and logging system."""

from __future__ import annotations

import json
import logging
import sys
import time
from contextvars import ContextVar
from dataclasses import dataclass, field
from typing import Any, Optional
from pathlib import Path


# Context variables for request tracing
_trace_id: ContextVar[Optional[str]] = ContextVar("trace_id", default=None)
_session_id: ContextVar[Optional[str]] = ContextVar("session_id", default=None)
_agent_id: ContextVar[Optional[str]] = ContextVar("agent_id", default=None)


@dataclass
class LogRecord:
    """Structured log record."""

    timestamp: float
    level: str
    logger: str
    message: str
    trace_id: Optional[str] = None
    session_id: Optional[str] = None
    agent_id: Optional[str] = None
    fields: dict[str, Any] = field(default_factory=dict)


class JSONFormatter(logging.Formatter):
    """JSON log formatter with context support."""

    def format(self, record: logging.LogRecord) -> str:
        log_data = {
            "timestamp": record.created,
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
            "trace_id": _trace_id.get(),
            "session_id": _session_id.get(),
            "agent_id": _agent_id.get(),
        }

        # Add extra fields
        for key, value in record.__dict__.items():
            if key not in (
                "name", "msg", "args", "created", "filename", "funcName",
                "levelname", "levelno", "lineno", "module", "msecs",
                "message", "pathname", "process", "processName",
                "relativeCreated", "thread", "threadName", "exc_info",
                "exc_text", "stack_info"
            ):
                log_data[key] = value

        return json.dumps(log_data, default=str)


class TextFormatter(logging.Formatter):
    """Human-readable text formatter with context."""

    def format(self, record: logging.LogRecord) -> str:
        trace = _trace_id.get()
        session = _session_id.get()
        agent = _agent_id.get()

        context_parts = []
        if trace:
            context_parts.append(f"trace={trace[:8]}")
        if session:
            context_parts.append(f"session={session[:8]}")
        if agent:
            context_parts.append(f"agent={agent}")

        context_str = f" [{', '.join(context_parts)}]" if context_parts else ""

        return f"{self.formatTime(record)} {record.levelname:<8} {record.name}{context_str}: {record.getMessage()}"


def setup_logging(
    level: str = "INFO",
    format: str = "text",
    output: str = "stdout",
    file_path: Optional[str] = None,
    max_file_size_mb: int = 100,
    backup_count: int = 5,
    redact_secrets: bool = True,
) -> None:
    """Configure logging for JET ENGINE."""
    log_level = getattr(logging, level.upper(), logging.INFO)

    # Clear existing handlers
    root_logger = logging.getLogger()
    root_logger.handlers.clear()
    root_logger.setLevel(log_level)

    # Choose formatter
    if format.lower() == "json":
        formatter = JSONFormatter()
    else:
        formatter = TextFormatter()

    # Configure handlers
    handlers = []

    if output in ("stdout", "both"):
        handler = logging.StreamHandler(sys.stdout)
        handler.setFormatter(formatter)
        handlers.append(handler)

    if output in ("stderr", "both"):
        handler = logging.StreamHandler(sys.stderr)
        handler.setFormatter(formatter)
        handlers.append(handler)

    if file_path:
        from logging.handlers import RotatingFileHandler
        Path(file_path).parent.mkdir(parents=True, exist_ok=True)
        handler = RotatingFileHandler(
            file_path,
            maxBytes=max_file_size_mb * 1024 * 1024,
            backupCount=backup_count,
            encoding="utf-8",
        )
        handler.setFormatter(formatter)
        handlers.append(handler)

    for handler in handlers:
        root_logger.addHandler(handler)

    # Set third-party loggers to WARNING
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)
    logging.getLogger("urllib3").setLevel(logging.WARNING)


def get_logger(name: str) -> logging.Logger:
    """Get a logger instance."""
    return logging.getLogger(name)


def set_trace_context(
    trace_id: Optional[str] = None,
    session_id: Optional[str] = None,
    agent_id: Optional[str] = None,
) -> None:
    """Set tracing context for current execution."""
    if trace_id is not None:
        _trace_id.set(trace_id)
    if session_id is not None:
        _session_id.set(session_id)
    if agent_id is not None:
        _agent_id.set(agent_id)


def get_trace_context() -> dict[str, Optional[str]]:
    """Get current tracing context."""
    return {
        "trace_id": _trace_id.get(),
        "session_id": _session_id.get(),
        "agent_id": _agent_id.get(),
    }


def trace_event(event: str, **fields: Any) -> None:
    """Log a structured trace event."""
    logger = get_logger("jet.trace")
    logger.info(event, extra=fields)


def trace_span(name: str):
    """Context manager for tracing a span of execution."""
    return _TraceSpan(name)


class _TraceSpan:
    """Context manager for tracing execution spans."""

    def __init__(self, name: str):
        self.name = name
        self.start_time: Optional[float] = None
        self.trace_id = _trace_id.get()

    def __enter__(self):
        self.start_time = time.time()
        trace_event(f"{self.name}_start", trace_id=self.trace_id)
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        duration = time.time() - self.start_time if self.start_time else 0
        if exc_type:
            trace_event(
                f"{self.name}_error",
                trace_id=self.trace_id,
                error=str(exc_val),
                duration_ms=duration * 1000,
            )
        else:
            trace_event(
                f"{self.name}_end",
                trace_id=self.trace_id,
                duration_ms=duration * 1000,
            )


# Health check support
_health_checks: dict[str, callable] = {}


def register_health_check(name: str, check_func: callable) -> None:
    """Register a health check function."""
    _health_checks[name] = check_func


async def run_health_checks() -> dict[str, Any]:
    """Run all registered health checks."""
    results = {}
    for name, check_func in _health_checks.items():
        try:
            if asyncio.iscoroutinefunction(check_func):
                result = await check_func()
            else:
                result = check_func()
            results[name] = {"status": "healthy", "details": result}
        except Exception as e:
            results[name] = {"status": "unhealthy", "error": str(e)}
    return results


import asyncio