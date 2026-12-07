"""JET ENGINE protocols.

Standardized communication protocols for agent-to-agent interaction.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime, timezone
from enum import Enum
from typing import Any, Optional

from ..telemetry import trace_event


class MessageType(Enum):
    """Message types for agent communication."""

    REQUEST = "request"
    RESPONSE = "response"
    NOTIFICATION = "notification"
    ERROR = "error"
    HEARTBEAT = "heartbeat"
    CAPABILITIES = "capabilities"
    DELEGATE = "delegate"
    DELEGATE_RESULT = "delegate_result"


class ProtocolVersion(Enum):
    """Protocol versions."""

    V1 = "1.0"


@dataclass
class ProtocolMessage:
    """Standard protocol message."""

    message_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    message_type: MessageType = MessageType.REQUEST
    protocol_version: ProtocolVersion = ProtocolVersion.V1
    source_agent_id: str = ""
    target_agent_id: str = ""
    correlation_id: str | None = None
    payload: dict[str, Any] = field(default_factory=dict)
    metadata: dict[str, Any] = field(default_factory=dict)
    timestamp: datetime = field(default_factory=datetime.utcnow)

    def to_dict(self) -> dict[str, Any]:
        """Serialize to dictionary."""
        return {
            "message_id": self.message_id,
            "message_type": self.message_type.value,
            "protocol_version": self.protocol_version.value,
            "source_agent_id": self.source_agent_id,
            "target_agent_id": self.target_agent_id,
            "correlation_id": self.correlation_id,
            "payload": self.payload,
            "metadata": self.metadata,
            "timestamp": self.timestamp.isoformat(),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ProtocolMessage:
        """Deserialize from dictionary."""
        return cls(
            message_id=data.get("message_id", str(uuid.uuid4())),
            message_type=MessageType(data.get("message_type", "request")),
            protocol_version=ProtocolVersion(data.get("protocol_version", "1.0")),
            source_agent_id=data.get("source_agent_id", ""),
            target_agent_id=data.get("target_agent_id", ""),
            correlation_id=data.get("correlation_id"),
            payload=data.get("payload", {}),
            metadata=data.get("metadata", {}),
            timestamp=datetime.fromisoformat(data["timestamp"]) if data.get("timestamp") else datetime.now(UTC),
        )

    def create_response(
        self,
        payload: dict[str, Any],
        source_agent_id: str,
        message_type: MessageType = MessageType.RESPONSE,
    ) -> ProtocolMessage:
        """Create a response message."""
        return ProtocolMessage(
            message_type=message_type,
            source_agent_id=source_agent_id,
            target_agent_id=self.source_agent_id,
            correlation_id=self.message_id,
            payload=payload,
        )

    def create_error(
        self,
        error: str,
        source_agent_id: str,
        error_code: str = "INTERNAL_ERROR",
    ) -> ProtocolMessage:
        """Create an error response."""
        return ProtocolMessage(
            message_type=MessageType.ERROR,
            source_agent_id=source_agent_id,
            target_agent_id=self.source_agent_id,
            correlation_id=self.message_id,
            payload={"error": error, "error_code": error_code},
        )


class ProtocolHandler:
    """Handles protocol messages."""

    def __init__(self, agent_id: str):
        self.agent_id = agent_id
        self._handlers: dict[MessageType, Callable] = {}

    def register_handler(self, message_type: MessageType, handler: Callable) -> None:
        """Register a message handler."""
        self._handlers[message_type] = handler

    async def handle(self, message: ProtocolMessage) -> ProtocolMessage | None:
        """Handle an incoming message."""
        trace_event("protocol.received", message_type=message.message_type.value, source=message.source_agent_id)

        handler = self._handlers.get(message.message_type)
        if handler:
            try:
                response = await handler(message)
                if response:
                    trace_event("protocol.responding", message_type=response.message_type.value)
                return response
            except Exception as e:
                trace_event("protocol.handler_error", error=str(e))
                return message.create_error(str(e), self.agent_id)
        else:
            trace_event("protocol.no_handler", message_type=message.message_type.value)
            return message.create_error(
                f"No handler for message type: {message.message_type.value}",
                self.agent_id,
                "NO_HANDLER",
            )


class AgentProtocol:
    """High-level agent communication protocol."""

    def __init__(self, agent_id: str, handler: ProtocolHandler):
        self.agent_id = agent_id
        self.handler = handler
        self._pending_requests: dict[str, asyncio.Future] = {}

    async def send_request(
        self,
        target_agent_id: str,
        action: str,
        payload: dict[str, Any],
        timeout: float = 30.0,
    ) -> ProtocolMessage:
        """Send a request and wait for response."""
        import asyncio

        message = ProtocolMessage(
            message_type=MessageType.REQUEST,
            source_agent_id=self.agent_id,
            target_agent_id=target_agent_id,
            payload={"action": action, **payload},
        )

        # Create future for response
        future = asyncio.get_event_loop().create_future()
        self._pending_requests[message.message_id] = future

        # Send message (would be implemented with actual transport)
        await self._send(message)

        try:
            response = await asyncio.wait_for(future, timeout=timeout)
            return response
        except TimeoutError:
            del self._pending_requests[message.message_id]
            raise TimeoutError(f"Request to {target_agent_id} timed out")
        except Exception:
            del self._pending_requests[message.message_id]
            raise

    async def send_notification(
        self,
        target_agent_id: str,
        event: str,
        payload: dict[str, Any],
    ) -> None:
        """Send a notification (fire and forget)."""
        message = ProtocolMessage(
            message_type=MessageType.NOTIFICATION,
            source_agent_id=self.agent_id,
            target_agent_id=target_agent_id,
            payload={"event": event, **payload},
        )
        await self._send(message)

    async def _send(self, message: ProtocolMessage) -> None:
        """Send a message (transport implementation needed)."""
        # This would be implemented with actual transport (WebSocket, HTTP, etc.)
        trace_event("protocol.sent", target=message.target_agent_id, type=message.message_type.value)

    def handle_response(self, message: ProtocolMessage) -> None:
        """Handle a response to a pending request."""
        if message.correlation_id in self._pending_requests:
            future = self._pending_requests.pop(message.correlation_id)
            if not future.done():
                future.set_result(message)


import asyncio
