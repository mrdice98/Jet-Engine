"""Agent Communicator - Handles message passing between agents."""

from __future__ import annotations

import asyncio
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any, Callable, Optional

from ..telemetry import trace_event


class MessageType(Enum):
    """Types of inter-agent messages."""
    REQUEST = "request"
    RESPONSE = "response"
    NOTIFICATION = "notification"
    ERROR = "error"
    HEARTBEAT = "heartbeat"


class MessagePriority(Enum):
    """Message priority levels."""
    LOW = 0
    NORMAL = 50
    HIGH = 100
    CRITICAL = 200


@dataclass
class AgentMessage:
    """Message between agents."""
    message_id: str
    message_type: MessageType
    source_agent_id: str
    target_agent_id: str
    payload: dict[str, Any] = field(default_factory=dict)
    correlation_id: Optional[str] = None  # For request/response pairing
    priority: MessagePriority = MessagePriority.NORMAL
    timestamp: datetime = field(default_factory=datetime.utcnow)
    expires_at: Optional[datetime] = None
    metadata: dict[str, Any] = field(default_factory=dict)
    
    def to_dict(self) -> dict[str, Any]:
        return {
            "message_id": self.message_id,
            "message_type": self.message_type.value,
            "source_agent_id": self.source_agent_id,
            "target_agent_id": self.target_agent_id,
            "payload": self.payload,
            "correlation_id": self.correlation_id,
            "priority": self.priority.value,
            "timestamp": self.timestamp.isoformat(),
            "expires_at": self.expires_at.isoformat() if self.expires_at else None,
            "metadata": self.metadata,
        }
    
    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> AgentMessage:
        return cls(
            message_id=data["message_id"],
            message_type=MessageType(data["message_type"]),
            source_agent_id=data["source_agent_id"],
            target_agent_id=data["target_agent_id"],
            payload=data.get("payload", {}),
            correlation_id=data.get("correlation_id"),
            priority=MessagePriority(data.get("priority", 50)),
            timestamp=datetime.fromisoformat(data["timestamp"]),
            expires_at=datetime.fromisoformat(data["expires_at"]) if data.get("expires_at") else None,
            metadata=data.get("metadata", {}),
        )


class AgentCommunicator:
    """Handles communication between agents."""
    
    def __init__(self):
        self._message_handlers: dict[str, list[Callable]] = {}
        self._pending_responses: dict[str, asyncio.Future] = {}
        self._message_queues: dict[str, asyncio.Queue] = {}
        self._running = False
        self._router_task: Optional[asyncio.Task] = None
    
    def register_agent(self, agent_id: str) -> None:
        """Register an agent for message routing."""
        if agent_id not in self._message_queues:
            self._message_queues[agent_id] = asyncio.Queue()
            self._message_handlers[agent_id] = []
    
    def unregister_agent(self, agent_id: str) -> None:
        """Unregister an agent."""
        self._message_queues.pop(agent_id, None)
        self._message_handlers.pop(agent_id, None)
    
    def add_message_handler(
        self,
        agent_id: str,
        handler: Callable[[AgentMessage], Any],
        message_types: Optional[list[MessageType]] = None,
    ) -> None:
        """Add a message handler for an agent."""
        if agent_id not in self._message_handlers:
            self.register_agent(agent_id)
        
        self._message_handlers[agent_id].append({
            "handler": handler,
            "types": message_types or list(MessageType),
        })
    
    async def send_message(self, message: AgentMessage) -> bool:
        """Send a message to an agent."""
        target_queue = self._message_queues.get(message.target_agent_id)
        if not target_queue:
            trace_event("message_send_failed", 
                       target=message.target_agent_id,
                       reason="agent_not_registered")
            return False
        
        await target_queue.put(message)
        trace_event("message_sent",
                   message_id=message.message_id,
                   type=message.message_type.value,
                   source=message.source_agent_id,
                   target=message.target_agent_id)
        return True
    
    async def send_request(
        self,
        source_agent_id: str,
        target_agent_id: str,
        payload: dict[str, Any],
        timeout: float = 30.0,
        priority: MessagePriority = MessagePriority.NORMAL,
    ) -> Optional[AgentMessage]:
        """Send a request and wait for response."""
        correlation_id = str(uuid.uuid4())
        message_id = str(uuid.uuid4())
        
        request = AgentMessage(
            message_id=message_id,
            message_type=MessageType.REQUEST,
            source_agent_id=source_agent_id,
            target_agent_id=target_agent_id,
            payload=payload,
            correlation_id=correlation_id,
            priority=priority,
        )
        
        # Create future for response
        future = asyncio.get_event_loop().create_future()
        self._pending_responses[correlation_id] = future
        
        # Send request
        await self.send_message(request)
        
        try:
            response = await asyncio.wait_for(future, timeout=timeout)
            return response
        except asyncio.TimeoutError:
            trace_event("request_timeout", correlation_id=correlation_id)
            return None
        finally:
            self._pending_responses.pop(correlation_id, None)
    
    async def send_notification(
        self,
        source_agent_id: str,
        target_agent_id: str,
        payload: dict[str, Any],
        priority: MessagePriority = MessagePriority.NORMAL,
    ) -> bool:
        """Send a notification (no response expected)."""
        message = AgentMessage(
            message_id=str(uuid.uuid4()),
            message_type=MessageType.NOTIFICATION,
            source_agent_id=source_agent_id,
            target_agent_id=target_agent_id,
            payload=payload,
            priority=priority,
        )
        return await self.send_message(message)
    
    async def broadcast(
        self,
        source_agent_id: str,
        payload: dict[str, Any],
        exclude: Optional[list[str]] = None,
        message_type: MessageType = MessageType.NOTIFICATION,
    ) -> int:
        """Broadcast message to all registered agents."""
        exclude = exclude or []
        count = 0
        
        for agent_id in self._message_queues:
            if agent_id != source_agent_id and agent_id not in exclude:
                message = AgentMessage(
                    message_id=str(uuid.uuid4()),
                    message_type=message_type,
                    source_agent_id=source_agent_id,
                    target_agent_id=agent_id,
                    payload=payload,
                )
                if await self.send_message(message):
                    count += 1
        
        return count
    
    async def start(self) -> None:
        """Start the message router."""
        if self._running:
            return
        
        self._running = True
        self._router_task = asyncio.create_task(self._route_messages())
        trace_event("communicator_started")
    
    async def stop(self) -> None:
        """Stop the message router."""
        self._running = False
        if self._router_task:
            self._router_task.cancel()
            try:
                await self._router_task
            except asyncio.CancelledError:
                pass
        trace_event("communicator_stopped")
    
    async def _route_messages(self) -> None:
        """Route messages to handlers."""
        while self._running:
            try:
                # Check all queues
                for agent_id, queue in self._message_queues.items():
                    try:
                        message = await asyncio.wait_for(queue.get(), timeout=0.1)
                        await self._deliver_message(agent_id, message)
                    except asyncio.TimeoutError:
                        continue
            except asyncio.CancelledError:
                break
            except Exception as e:
                trace_event("message_router_error", error=str(e))
    
    async def _deliver_message(self, agent_id: str, message: AgentMessage) -> None:
        """Deliver message to agent handlers."""
        # Check if it's a response to a pending request
        if message.correlation_id and message.correlation_id in self._pending_responses:
            future = self._pending_responses.pop(message.correlation_id)
            if not future.done():
                future.set_result(message)
            return
        
        # Deliver to handlers
        handlers = self._message_handlers.get(agent_id, [])
        for handler_info in handlers:
            if message.message_type in handler_info["types"]:
                try:
                    handler = handler_info["handler"]
                    if asyncio.iscoroutinefunction(handler):
                        await handler(message)
                    else:
                        await asyncio.to_thread(handler, message)
                except Exception as e:
                    trace_event("message_handler_error",
                               agent_id=agent_id,
                               message_id=message.message_id,
                               error=str(e))
        
        trace_event("message_delivered",
                   message_id=message.message_id,
                   target=agent_id,
                   type=message.message_type.value)
    
    def get_queue_size(self, agent_id: str) -> int:
        """Get message queue size for an agent."""
        queue = self._message_queues.get(agent_id)
        return queue.qsize() if queue else 0
    
    def get_stats(self) -> dict[str, Any]:
        """Get communicator statistics."""
        return {
            "registered_agents": len(self._message_queues),
            "queue_sizes": {
                agent_id: queue.qsize()
                for agent_id, queue in self._message_queues.items()
            },
            "pending_responses": len(self._pending_responses),
        }


async def create_agent_communicator() -> AgentCommunicator:
    """Factory to create agent communicator."""
    comm = AgentCommunicator()
    await comm.start()
    return comm