"""JET ENGINE session management.

Handles session lifecycle, persistence, and state.
"""

from __future__ import annotations

import asyncio
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any, Optional

from ..agent import AgentSession, ChatMessage
from ..config import SessionConfig
from ..telemetry import trace_event


class SessionState(Enum):
    """Session lifecycle states."""

    CREATED = "created"
    ACTIVE = "active"
    PAUSED = "paused"
    CLOSED = "closed"
    ERROR = "error"


@dataclass
class SessionMetadata:
    """Extended session metadata."""

    session_id: str
    agent_id: str
    state: SessionState = SessionState.CREATED
    created_at: datetime = field(default_factory=datetime.utcnow)
    updated_at: datetime = field(default_factory=datetime.utcnow)
    closed_at: Optional[datetime] = None
    message_count: int = 0
    total_tokens: int = 0
    total_duration_ms: float = 0
    metadata: dict[str, Any] = field(default_factory=dict)
    tags: list[str] = field(default_factory=list)


class SessionManager:
    """Manages agent sessions."""

    def __init__(self, config: Optional[SessionConfig] = None):
        self.config = config or SessionConfig()
        self._sessions: dict[str, SessionMetadata] = {}
        self._active_session: Optional[str] = None

    def create_session(
        self,
        agent_id: str,
        session_id: Optional[str] = None,
        metadata: Optional[dict[str, Any]] = None,
        tags: Optional[list[str]] = None,
    ) -> SessionMetadata:
        """Create a new session."""
        session_id = session_id or str(uuid.uuid4())
        session = SessionMetadata(
            session_id=session_id,
            agent_id=agent_id,
            state=SessionState.CREATED,
            metadata=metadata or {},
            tags=tags or [],
        )
        self._sessions[session_id] = session
        return session

    def get_session(self, session_id: str) -> Optional[SessionMetadata]:
        """Get session metadata by ID."""
        return self._sessions.get(session_id)

    def get_active_session(self) -> Optional[SessionMetadata]:
        """Get the currently active session."""
        if self._active_session:
            return self._sessions.get(self._active_session)
        return None

    def set_active_session(self, session_id: str) -> None:
        """Set the active session."""
        if session_id in self._sessions:
            self._active_session = session_id
            self._sessions[session_id].state = SessionState.ACTIVE

    def list_sessions(
        self,
        agent_id: Optional[str] = None,
        state: Optional[SessionState] = None,
    ) -> list[SessionMetadata]:
        """List sessions with optional filters."""
        sessions = list(self._sessions.values())
        if agent_id:
            sessions = [s for s in sessions if s.agent_id == agent_id]
        if state:
            sessions = [s for s in sessions if s.state == state]
        return sorted(sessions, key=lambda s: s.created_at, reverse=True)

    def update_session(
        self,
        session_id: str,
        message_count: Optional[int] = None,
        tokens_used: Optional[int] = None,
        duration_ms: Optional[float] = None,
        metadata: Optional[dict[str, Any]] = None,
    ) -> None:
        """Update session statistics."""
        session = self._sessions.get(session_id)
        if session:
            if message_count is not None:
                session.message_count = message_count
            if tokens_used is not None:
                session.total_tokens += tokens_used
            if duration_ms is not None:
                session.total_duration_ms += duration_ms
            if metadata:
                session.metadata.update(metadata)
            session.updated_at = datetime.utcnow()

    def close_session(self, session_id: str) -> bool:
        """Close a session."""
        session = self._sessions.get(session_id)
        if session:
            session.state = SessionState.CLOSED
            session.closed_at = datetime.utcnow()
            if self._active_session == session_id:
                self._active_session = None
            trace_event("session.closed", session_id=session_id, agent_id=session.agent_id)
            return True
        return False

    def pause_session(self, session_id: str) -> bool:
        """Pause a session."""
        session = self._sessions.get(session_id)
        if session and session.state == SessionState.ACTIVE:
            session.state = SessionState.PAUSED
            return True
        return False

    def resume_session(self, session_id: str) -> bool:
        """Resume a paused session."""
        session = self._sessions.get(session_id)
        if session and session.state == SessionState.PAUSED:
            session.state = SessionState.ACTIVE
            return True
        return False

    def delete_session(self, session_id: str) -> bool:
        """Delete a session."""
        if session_id in self._sessions:
            del self._sessions[session_id]
            if self._active_session == session_id:
                self._active_session = None
            return True
        return False

    def cleanup_old_sessions(self, max_age_days: int = 30) -> int:
        """Remove sessions older than max_age_days."""
        cutoff = datetime.utcnow().timestamp() - (max_age_days * 86400)
        to_delete = [
            sid for sid, session in self._sessions.items()
            if session.created_at.timestamp() < cutoff and session.state == SessionState.CLOSED
        ]
        for sid in to_delete:
            del self._sessions[sid]
        return len(to_delete)


class SessionStore:
    """Abstract session persistence store."""

    async def save(self, session: AgentSession) -> None:
        """Save session to store."""
        raise NotImplementedError

    async def load(self, session_id: str) -> Optional[AgentSession]:
        """Load session from store."""
        raise NotImplementedError

    async def delete(self, session_id: str) -> bool:
        """Delete session from store."""
        raise NotImplementedError

    async def list(self, agent_id: Optional[str] = None) -> list[str]:
        """List session IDs."""
        raise NotImplementedError


class InMemorySessionStore(SessionStore):
    """In-memory session store for development/testing."""

    def __init__(self):
        self._sessions: dict[str, AgentSession] = {}

    async def save(self, session: AgentSession) -> None:
        self._sessions[session.session_id] = session

    async def load(self, session_id: str) -> Optional[AgentSession]:
        return self._sessions.get(session_id)

    async def delete(self, session_id: str) -> bool:
        if session_id in self._sessions:
            del self._sessions[session_id]
            return True
        return False

    async def list(self, agent_id: Optional[str] = None) -> list[str]:
        if agent_id:
            return [sid for sid, s in self._sessions.items() if s.agent_id == agent_id]
        return list(self._sessions.keys())


class FileSessionStore(SessionStore):
    """File-based session store."""

    def __init__(self, base_path: str):
        import os
        self.base_path = base_path
        os.makedirs(base_path, exist_ok=True)

    def _session_path(self, session_id: str) -> str:
        import os
        return os.path.join(self.base_path, f"{session_id}.json")

    async def save(self, session: AgentSession) -> None:
        import json
        import os
        path = self._session_path(session.session_id)
        data = {
            "session_id": session.session_id,
            "agent_id": session.agent_id,
            "messages": [
                {
                    "role": m.role,
                    "content": m.content,
                    "name": m.name,
                    "tool_call_id": m.tool_call_id,
                    "tool_calls": m.tool_calls,
                }
                for m in session.messages
            ],
            "metadata": session.metadata,
            "created_at": session.created_at,
            "updated_at": session.updated_at,
        }
        with open(path, "w") as f:
            json.dump(data, f)

    async def load(self, session_id: str) -> Optional[AgentSession]:
        import json
        import os
        path = self._session_path(session_id)
        if not os.path.exists(path):
            return None
        with open(path, "r") as f:
            data = json.load(f)
        session = AgentSession(
            session_id=data["session_id"],
            agent_id=data["agent_id"],
            messages=[
                ChatMessage(
                    role=m["role"],
                    content=m["content"],
                    name=m.get("name"),
                    tool_call_id=m.get("tool_call_id"),
                    tool_calls=m.get("tool_calls"),
                )
                for m in data["messages"]
            ],
            metadata=data["metadata"],
            created_at=data["created_at"],
            updated_at=data["updated_at"],
        )
        return session

    async def delete(self, session_id: str) -> bool:
        import os
        path = self._session_path(session_id)
        if os.path.exists(path):
            os.remove(path)
            return True
        return False

    async def list(self, agent_id: Optional[str] = None) -> list[str]:
        import os
        sessions = []
        for filename in os.listdir(self.base_path):
            if filename.endswith(".json"):
                session_id = filename[:-5]
                if agent_id:
                    session = await self.load(session_id)
                    if session and session.agent_id == agent_id:
                        sessions.append(session_id)
                else:
                    sessions.append(session_id)
        return sessions


__all__ = [
    "SessionState",
    "SessionMetadata",
    "SessionManager",
    "SessionStore",
    "InMemorySessionStore",
    "FileSessionStore",
]