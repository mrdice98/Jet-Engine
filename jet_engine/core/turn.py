"""JET ENGINE turn management.

Handles individual turns in a conversation.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any, Optional

from ..agent import ChatMessage
from ..providers import ToolDefinition


class TurnPhase(Enum):
    """Phases of a conversation turn."""

    INIT = "init"
    USER_INPUT = "user_input"
    PROVIDER_REQUEST = "provider_request"
    PROVIDER_RESPONSE = "provider_response"
    TOOL_EXECUTION = "tool_execution"
    TOOL_RESULT = "tool_result"
    COMPLETE = "complete"
    ERROR = "error"


@dataclass
class Turn:
    """Represents a single turn in a conversation."""

    turn_id: str
    turn_number: int
    phase: TurnPhase = TurnPhase.INIT
    user_message: Optional[ChatMessage] = None
    assistant_message: Optional[ChatMessage] = None
    tool_calls: list[dict[str, Any]] = field(default_factory=list)
    tool_results: list[dict[str, Any]] = field(default_factory=list)
    provider_request: Optional[dict[str, Any]] = None
    provider_response: Optional[dict[str, Any]] = None
    error: Optional[str] = None
    metadata: dict[str, Any] = field(default_factory=dict)
    started_at: datetime = field(default_factory=datetime.utcnow)
    completed_at: Optional[datetime] = None

    def complete(self) -> None:
        """Mark turn as complete."""
        self.phase = TurnPhase.COMPLETE
        self.completed_at = datetime.utcnow()

    def fail(self, error: str) -> None:
        """Mark turn as failed."""
        self.phase = TurnPhase.ERROR
        self.error = error
        self.completed_at = datetime.utcnow()

    def duration_ms(self) -> Optional[float]:
        """Get turn duration in milliseconds."""
        if self.completed_at:
            return (self.completed_at - self.started_at).total_seconds() * 1000
        return None


@dataclass
class TurnContext:
    """Context for a single turn execution."""

    turn: Turn
    agent_id: str
    session_id: str
    provider: str
    model: str
    tools: list[ToolDefinition] = field(default_factory=list)
    temperature: float = 0.7
    max_tokens: Optional[int] = None
    metadata: dict[str, Any] = field(default_factory=dict)


class TurnManager:
    """Manages turn execution and state."""

    def __init__(self):
        self._turns: dict[str, Turn] = {}
        self._current_turn: Optional[Turn] = None

    def create_turn(self, turn_number: int, session_id: str, agent_id: str) -> Turn:
        """Create a new turn."""
        turn = Turn(
            turn_id=f"{session_id}-turn-{turn_number}",
            turn_number=turn_number,
        )
        self._turns[turn.turn_id] = turn
        self._current_turn = turn
        return turn

    def get_turn(self, turn_id: str) -> Optional[Turn]:
        """Get a turn by ID."""
        return self._turns.get(turn_id)

    def get_current_turn(self) -> Optional[Turn]:
        """Get the current turn."""
        return self._current_turn

    def list_turns(self, session_id: Optional[str] = None) -> list[Turn]:
        """List all turns, optionally filtered by session."""
        turns = list(self._turns.values())
        if session_id:
            turns = [t for t in turns if t.turn_id.startswith(session_id)]
        return sorted(turns, key=lambda t: t.turn_number)

    def clear(self) -> None:
        """Clear all turns."""
        self._turns.clear()
        self._current_turn = None


# Turn processing utilities
def build_provider_messages(
    messages: list[ChatMessage],
    system_instructions: Optional[str] = None,
) -> list[dict[str, Any]]:
    """Build provider-compatible message format."""
    provider_messages = []

    if system_instructions:
        provider_messages.append({"role": "system", "content": system_instructions})

    for msg in messages:
        provider_msg = {"role": msg.role, "content": msg.content}
        
        if msg.name:
            provider_msg["name"] = msg.name
        if msg.tool_call_id:
            provider_msg["tool_call_id"] = msg.tool_call_id
        if msg.tool_calls:
            provider_msg["tool_calls"] = msg.tool_calls

        provider_messages.append(provider_msg)

    return provider_messages


def extract_tool_calls(message: dict[str, Any]) -> list[dict[str, Any]]:
    """Extract tool calls from provider response message."""
    return message.get("tool_calls", [])


def format_tool_result(
    tool_call_id: str,
    name: str,
    content: str,
    error: Optional[str] = None,
) -> dict[str, Any]:
    """Format a tool result for the provider."""
    result = {
        "role": "tool",
        "tool_call_id": tool_call_id,
        "name": name,
        "content": content,
    }
    if error:
        result["error"] = error
    return result


__all__ = [
    "TurnPhase",
    "Turn",
    "TurnContext",
    "TurnManager",
    "build_provider_messages",
    "extract_tool_calls",
    "format_tool_result",
]