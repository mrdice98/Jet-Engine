"""JET ENGINE memory management.

Provides conversation history, knowledge storage, and retrieval.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any, Optional

from ..agent import ChatMessage
from ..config import MemoryConfig
from ..telemetry import trace_event


class MemoryType(Enum):
    """Types of memory."""

    CONVERSATION = "conversation"
    FACT = "fact"
    PROCEDURAL = "procedural"
    EPISODIC = "episodic"
    SEMANTIC = "semantic"


@dataclass
class MemoryEntry:
    """A single memory entry."""

    memory_id: str
    memory_type: MemoryType
    content: str
    metadata: dict[str, Any] = field(default_factory=dict)
    tags: list[str] = field(default_factory=list)
    importance: float = 1.0
    created_at: datetime = field(default_factory=datetime.utcnow)
    accessed_at: datetime = field(default_factory=datetime.utcnow)
    access_count: int = 0

    def access(self) -> None:
        """Record an access."""
        self.accessed_at = datetime.utcnow()
        self.access_count += 1


class MemoryStore:
    """Abstract memory store."""

    async def add(self, entry: MemoryEntry) -> None:
        raise NotImplementedError

    async def get(self, memory_id: str) -> Optional[MemoryEntry]:
        raise NotImplementedError

    async def search(
        self,
        query: str,
        memory_type: Optional[MemoryType] = None,
        limit: int = 10,
    ) -> list[MemoryEntry]:
        raise NotImplementedError

    async def delete(self, memory_id: str) -> bool:
        raise NotImplementedError

    async def clear(self, memory_type: Optional[MemoryType] = None) -> int:
        raise NotImplementedError


class InMemoryMemoryStore(MemoryStore):
    """In-memory memory store."""

    def __init__(self):
        self._memories: dict[str, MemoryEntry] = {}

    async def add(self, entry: MemoryEntry) -> None:
        self._memories[entry.memory_id] = entry

    async def get(self, memory_id: str) -> Optional[MemoryEntry]:
        entry = self._memories.get(memory_id)
        if entry:
            entry.access()
        return entry

    async def search(
        self,
        query: str,
        memory_type: Optional[MemoryType] = None,
        limit: int = 10,
    ) -> list[MemoryEntry]:
        # Simple text search
        results = []
        query_lower = query.lower()
        for entry in self._memories.values():
            if memory_type and entry.memory_type != memory_type:
                continue
            if query_lower in entry.content.lower():
                entry.access()
                results.append(entry)
        # Sort by importance and recency
        results.sort(key=lambda e: (e.importance, e.accessed_at), reverse=True)
        return results[:limit]

    async def delete(self, memory_id: str) -> bool:
        if memory_id in self._memories:
            del self._memories[memory_id]
            return True
        return False

    async def clear(self, memory_type: Optional[MemoryType] = None) -> int:
        if memory_type:
            to_delete = [
                mid for mid, entry in self._memories.items()
                if entry.memory_type == memory_type
            ]
        else:
            to_delete = list(self._memories.keys())
        for mid in to_delete:
            del self._memories[mid]
        return len(to_delete)


class MemoryManager:
    """Manages agent memory."""

    def __init__(
        self,
        config: Optional[MemoryConfig] = None,
        store: Optional[MemoryStore] = None,
    ):
        self.config = config or MemoryConfig()
        self.store = store or InMemoryMemoryStore()
        self._conversation_buffer: list[ChatMessage] = []

    async def add_conversation(self, messages: list[ChatMessage]) -> None:
        """Add conversation messages to memory."""
        for msg in messages:
            entry = MemoryEntry(
                memory_id=str(uuid.uuid4()),
                memory_type=MemoryType.CONVERSATION,
                content=f"{msg.role}: {msg.content}",
                metadata={"role": msg.role, "name": msg.name},
            )
            await self.store.add(entry)

    async def add_fact(self, content: str, tags: Optional[list[str]] = None, importance: float = 1.0) -> str:
        """Add a fact to memory."""
        entry = MemoryEntry(
            memory_id=str(uuid.uuid4()),
            memory_type=MemoryType.FACT,
            content=content,
            tags=tags or [],
            importance=importance,
        )
        await self.store.add(entry)
        return entry.memory_id

    async def search(
        self,
        query: str,
        memory_type: Optional[MemoryType] = None,
        limit: int = 10,
    ) -> list[MemoryEntry]:
        """Search memory."""
        return await self.store.search(query, memory_type, limit)

    async def get_relevant_context(
        self,
        query: str,
        max_tokens: int = 2000,
    ) -> str:
        """Get relevant context for a query."""
        entries = await self.search(query, limit=20)
        
        context_parts = []
        total_tokens = 0
        
        for entry in entries:
            entry_tokens = len(entry.content) // 4  # Rough estimate
            if total_tokens + entry_tokens > max_tokens:
                break
            context_parts.append(f"[{entry.memory_type.value}] {entry.content}")
            total_tokens += entry_tokens

        return "\n".join(context_parts)

    async def clear_conversation(self) -> int:
        """Clear conversation memory."""
        return await self.store.clear(MemoryType.CONVERSATION)

    async def clear_all(self) -> int:
        """Clear all memory."""
        return await self.store.clear()


__all__ = [
    "MemoryType",
    "MemoryEntry",
    "MemoryStore",
    "InMemoryMemoryStore",
    "MemoryManager",
]