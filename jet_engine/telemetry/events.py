"""JET ENGINE telemetry events.

Standardized event definitions for tracing and monitoring.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Optional
import uuid


@dataclass
class TelemetryEvent:
    """Base telemetry event."""

    event_type: str
    timestamp: datetime = field(default_factory=datetime.utcnow)
    trace_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    session_id: Optional[str] = None
    agent_id: Optional[str] = None
    fields: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "event_type": self.event_type,
            "timestamp": self.timestamp.isoformat(),
            "trace_id": self.trace_id,
            "session_id": self.session_id,
            "agent_id": self.agent_id,
            **self.fields,
        }


# Agent lifecycle events
@dataclass
class AgentInitializedEvent(TelemetryEvent):
    """Agent initialization event."""

    def __init__(
        self,
        agent_id: str,
        session_id: str,
        provider: str,
        model: str,
        **fields,
    ):
        super().__init__(
            event_type="agent.initialized",
            agent_id=agent_id,
            session_id=session_id,
            fields={"provider": provider, "model": model, **fields},
        )


@dataclass
class AgentRunStartEvent(TelemetryEvent):
    """Agent run start event."""

    def __init__(
        self,
        session_id: str,
        agent_id: Optional[str] = None,
        model: Optional[str] = None,
        **fields,
    ):
        super().__init__(
            event_type="agent.run.start",
            agent_id=agent_id,
            session_id=session_id,
            fields={"model": model, **fields} if model else fields,
        )


@dataclass
class AgentRunCompleteEvent(TelemetryEvent):
    """Agent run complete event."""

    def __init__(
        self,
        session_id: str,
        agent_id: Optional[str] = None,
        duration_ms: Optional[float] = None,
        tokens_used: Optional[int] = None,
        **fields,
    ):
        super().__init__(
            event_type="agent.run.complete",
            agent_id=agent_id,
            session_id=session_id,
            fields={
                "duration_ms": duration_ms,
                "tokens_used": tokens_used,
                **fields,
            },
        )


@dataclass
class AgentRunErrorEvent(TelemetryEvent):
    """Agent run error event."""

    def __init__(
        self,
        session_id: str,
        agent_id: Optional[str] = None,
        error: str = "",
        error_type: str = "",
        **fields,
    ):
        super().__init__(
            event_type="agent.run.error",
            agent_id=agent_id,
            session_id=session_id,
            fields={"error": error, "error_type": error_type, **fields},
        )


# Provider events
@dataclass
class ProviderRequestEvent(TelemetryEvent):
    """Provider request event."""

    def __init__(
        self,
        provider: str,
        model: str,
        session_id: Optional[str] = None,
        agent_id: Optional[str] = None,
        stream: bool = False,
        **fields,
    ):
        super().__init__(
            event_type="provider.request",
            agent_id=agent_id,
            session_id=session_id,
            fields={"provider": provider, "model": model, "stream": stream, **fields},
        )


@dataclass
class ProviderResponseEvent(TelemetryEvent):
    """Provider response event."""

    def __init__(
        self,
        provider: str,
        model: str,
        session_id: Optional[str] = None,
        agent_id: Optional[str] = None,
        duration_ms: Optional[float] = None,
        tokens_prompt: Optional[int] = None,
        tokens_completion: Optional[int] = None,
        **fields,
    ):
        super().__init__(
            event_type="provider.response",
            agent_id=agent_id,
            session_id=session_id,
            fields={
                "provider": provider,
                "model": model,
                "duration_ms": duration_ms,
                "tokens_prompt": tokens_prompt,
                "tokens_completion": tokens_completion,
                **fields,
            },
        )


@dataclass
class ProviderErrorEvent(TelemetryEvent):
    """Provider error event."""

    def __init__(
        self,
        provider: str,
        model: str,
        session_id: Optional[str] = None,
        agent_id: Optional[str] = None,
        error: str = "",
        error_type: str = "",
        status_code: Optional[int] = None,
        **fields,
    ):
        super().__init__(
            event_type="provider.error",
            agent_id=agent_id,
            session_id=session_id,
            fields={
                "provider": provider,
                "model": model,
                "error": error,
                "error_type": error_type,
                "status_code": status_code,
                **fields,
            },
        )


# Tool events
@dataclass
class ToolCallEvent(TelemetryEvent):
    """Tool call event."""

    def __init__(
        self,
        tool_name: str,
        session_id: Optional[str] = None,
        agent_id: Optional[str] = None,
        arguments: Optional[dict[str, Any]] = None,
        **fields,
    ):
        super().__init__(
            event_type="tool.call",
            agent_id=agent_id,
            session_id=session_id,
            fields={"tool_name": tool_name, "arguments": arguments, **fields},
        )


@dataclass
class ToolResultEvent(TelemetryEvent):
    """Tool result event."""

    def __init__(
        self,
        tool_name: str,
        session_id: Optional[str] = None,
        agent_id: Optional[str] = None,
        success: bool = True,
        duration_ms: Optional[float] = None,
        result: Optional[Any] = None,
        error: Optional[str] = None,
        **fields,
    ):
        super().__init__(
            event_type="tool.result",
            agent_id=agent_id,
            session_id=session_id,
            fields={
                "tool_name": tool_name,
                "success": success,
                "duration_ms": duration_ms,
                "result": result,
                "error": error,
                **fields,
            },
        )


# Session events
@dataclass
class SessionCreatedEvent(TelemetryEvent):
    """Session created event."""

    def __init__(
        self,
        session_id: str,
        agent_id: str,
        **fields,
    ):
        super().__init__(
            event_type="session.created",
            agent_id=agent_id,
            session_id=session_id,
            fields=fields,
        )


@dataclass
class SessionClosedEvent(TelemetryEvent):
    """Session closed event."""

    def __init__(
        self,
        session_id: str,
        agent_id: Optional[str] = None,
        duration_ms: Optional[float] = None,
        message_count: Optional[int] = None,
        **fields,
    ):
        super().__init__(
            event_type="session.closed",
            agent_id=agent_id,
            session_id=session_id,
            fields={
                "duration_ms": duration_ms,
                "message_count": message_count,
                **fields,
            },
        )


# Security events
@dataclass
class SecurityViolationEvent(TelemetryEvent):
    """Security violation event."""

    def __init__(
        self,
        policy: str,
        resource: str,
        session_id: Optional[str] = None,
        agent_id: Optional[str] = None,
        action: str = "",
        **fields,
    ):
        super().__init__(
            event_type="security.violation",
            agent_id=agent_id,
            session_id=session_id,
            fields={"policy": policy, "resource": resource, "action": action, **fields},
        )


# Configuration events
@dataclass
class ConfigLoadedEvent(TelemetryEvent):
    """Configuration loaded event."""

    def __init__(
        self,
        config_path: str,
        agent_id: str,
        **fields,
    ):
        super().__init__(
            event_type="config.loaded",
            agent_id=agent_id,
            fields={"config_path": config_path, **fields},
        )


# Event factory functions
def create_agent_initialized(
    agent_id: str,
    session_id: str,
    provider: str,
    model: str,
    **fields,
) -> AgentInitializedEvent:
    return AgentInitializedEvent(agent_id, session_id, provider, model, **fields)


def create_agent_run_start(
    session_id: str,
    agent_id: Optional[str] = None,
    model: Optional[str] = None,
    **fields,
) -> AgentRunStartEvent:
    return AgentRunStartEvent(session_id, agent_id, model, **fields)


def create_agent_run_complete(
    session_id: str,
    agent_id: Optional[str] = None,
    duration_ms: Optional[float] = None,
    tokens_used: Optional[int] = None,
    **fields,
) -> AgentRunCompleteEvent:
    return AgentRunCompleteEvent(session_id, agent_id, duration_ms, tokens_used, **fields)


def create_provider_request(
    provider: str,
    model: str,
    session_id: Optional[str] = None,
    agent_id: Optional[str] = None,
    stream: bool = False,
    **fields,
) -> ProviderRequestEvent:
    return ProviderRequestEvent(provider, model, session_id, agent_id, stream, **fields)


def create_provider_response(
    provider: str,
    model: str,
    session_id: Optional[str] = None,
    agent_id: Optional[str] = None,
    duration_ms: Optional[float] = None,
    tokens_prompt: Optional[int] = None,
    tokens_completion: Optional[int] = None,
    **fields,
) -> ProviderResponseEvent:
    return ProviderResponseEvent(
        provider, model, session_id, agent_id, duration_ms, tokens_prompt, tokens_completion, **fields
    )


def create_tool_call(
    tool_name: str,
    session_id: Optional[str] = None,
    agent_id: Optional[str] = None,
    arguments: Optional[dict[str, Any]] = None,
    **fields,
) -> ToolCallEvent:
    return ToolCallEvent(tool_name, session_id, agent_id, arguments, **fields)


def create_tool_result(
    tool_name: str,
    session_id: Optional[str] = None,
    agent_id: Optional[str] = None,
    success: bool = True,
    duration_ms: Optional[float] = None,
    result: Optional[Any] = None,
    error: Optional[str] = None,
    **fields,
) -> ToolResultEvent:
    return ToolResultEvent(
        tool_name, session_id, agent_id, success, duration_ms, result, error, **fields
    )


__all__ = [
    "TelemetryEvent",
    "AgentInitializedEvent",
    "AgentRunStartEvent",
    "AgentRunCompleteEvent",
    "AgentRunErrorEvent",
    "ProviderRequestEvent",
    "ProviderResponseEvent",
    "ProviderErrorEvent",
    "ToolCallEvent",
    "ToolResultEvent",
    "SessionCreatedEvent",
    "SessionClosedEvent",
    "SecurityViolationEvent",
    "ConfigLoadedEvent",
    "create_agent_initialized",
    "create_agent_run_start",
    "create_agent_run_complete",
    "create_provider_request",
    "create_provider_response",
    "create_tool_call",
    "create_tool_result",
]