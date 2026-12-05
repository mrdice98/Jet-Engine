"""Base Memory Types - Core memory abstractions."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any, Optional


class MemoryType(Enum):
    """Types of memory entries."""
    EPISODIC = "episodic"
    SEMANTIC = "semantic"
    PROCEDURAL = "procedural"
    WORKING = "working"
    CONTEXT = "context"
    FACT = "fact"


@dataclass
class MemoryEntry:
    """A single memory entry with metadata."""
    memory_id: str
    memory_type: MemoryType
    content: str
    metadata: dict[str, Any] = field(default_factory=dict)
    tags: list[str] = field(default_factory=list)
    importance: float = 1.0
    created_at: datetime = field(default_factory=datetime.utcnow)
    updated_at: datetime = field(default_factory=datetime.utcnow)
    expires_at: Optional[datetime] = None
    namespace: str = "global"
    agent_id: str = "unknown"

    def to_dict(self) -> dict[str, Any]:
        """Convert to dictionary for serialization."""
        return {
            "memory_id": self.memory_id,
            "memory_type": self.memory_type.value,
            "content": self.content,
            "metadata": self.metadata,
            "tags": self.tags,
            "importance": self.importance,
            "created_at": self.created_at.isoformat(),
            "updated_at": self.updated_at.isoformat(),
            "expires_at": self.expires_at.isoformat() if self.expires_at else None,
            "namespace": self.namespace,
            "agent_id": self.agent_id,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "MemoryEntry":
        """Create from dictionary."""
        return cls(
            memory_id=data["memory_id"],
            memory_type=MemoryType(data["memory_type"]),
            content=data["content"],
            metadata=data.get("metadata", {}),
            tags=data.get("tags", []),
            importance=data.get("importance", 1.0),
            created_at=datetime.fromisoformat(data["created_at"]),
            updated_at=datetime.fromisoformat(data["updated_at"]),
            expires_at=datetime.fromisoformat(data["expires_at"]) if data.get("expires_at") else None,
            namespace=data.get("namespace", "global"),
            agent_id=data.get("agent_id", "unknown"),
        )


class MemoryStore(ABC):
    """Abstract base class for memory storage backends."""

    @abstractmethod
    async def add(self, entry: MemoryEntry) -> str:
        """Add a memory entry. Returns the memory_id."""
        pass

    @abstractmethod
    async def get(self, memory_id: str) -> Optional[MemoryEntry]:
        """Get a memory entry by ID."""
        pass

    @abstractmethod
    async def update(self, entry: MemoryEntry) -> bool:
        """Update a memory entry. Returns True if successful."""
        pass

    @abstractmethod
    async def delete(self, memory_id: str) -> bool:
        """Delete a memory entry. Returns True if successful."""
        pass

    @abstractmethod
    async def search(
        self,
        query: str,
        namespace: str = "global",
        memory_type: Optional[MemoryType] = None,
        limit: int = 10,
        min_importance: float = 0.0,
    ) -> list[MemoryEntry]:
        """Search for memory entries."""
        pass

    @abstractmethod
    async def list_entries(
        self,
        namespace: str = "global",
        memory_type: Optional[MemoryType] = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[MemoryEntry]:
        """List memory entries with pagination."""
        pass

    @abstractmethod
    async def count(self, namespace: str = "global") -> int:
        """Count total entries in a namespace."""
        pass

    @abstractmethod
    async def clear(self, namespace: str = "global") -> int:
        """Clear all entries in a namespace. Returns count of deleted entries."""
        pass


class InMemoryMemoryStore(MemoryStore):
    """Simple in-memory implementation of MemoryStore."""

    def __init__(self):
        self._entries: dict[str, MemoryEntry] = {}

    async def add(self, entry: MemoryEntry) -> str:
        self._entries[entry.memory_id] = entry
        return entry.memory_id

    async def get(self, memory_id: str) -> Optional[MemoryEntry]:
        return self._entries.get(memory_id)

    async def update(self, entry: MemoryEntry) -> bool:
        if entry.memory_id in self._entries:
            entry.updated_at = datetime.utcnow()
            self._entries[entry.memory_id] = entry
            return True
        return False

    async def delete(self, memory_id: str) -> bool:
        if memory_id in self._entries:
            del self._entries[memory_id]
            return True
        return False

    async def search(
        self,
        query: str,
        namespace: str = "global",
        memory_type: Optional[MemoryType] = None,
        limit: int = 10,
        min_importance: float = 0.0,
    ) -> list[MemoryEntry]:
        results = []
        query_lower = query.lower()
        for entry in self._entries.values():
            if entry.namespace != namespace:
                continue
            if memory_type and entry.memory_type != memory_type:
                continue
            if entry.importance < min_importance:
                continue
            if query_lower in entry.content.lower():
                results.append(entry)
        results.sort(key=lambda e: e.importance, reverse=True)
        return results[:limit]

    async def list_entries(
        self,
        namespace: str = "global",
        memory_type: Optional[MemoryType] = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[MemoryEntry]:
        results = []
        for entry in self._entries.values():
            if entry.namespace != namespace:
                continue
            if memory_type and entry.memory_type != memory_type:
                continue
            results.append(entry)
        results.sort(key=lambda e: e.created_at, reverse=True)
        return results[offset:offset + limit]

    async def count(self, namespace: str = "global") -> int:
        return sum(1 for e in self._entries.values() if e.namespace == namespace)

    async def clear(self, namespace: str = "global") -> int:
        to_delete = [mid for mid, e in self._entries.items() if e.namespace == namespace]
        for mid in to_delete:
            del self._entries[mid]
        return len(to_delete)


class MemoryManager:
    """High-level memory management with namespace isolation."""

    def __init__(
        self,
        store: Optional[MemoryStore] = None,
        config: Optional[dict[str, Any]] = None,
    ):
        from jet_engine.config import MemoryConfig
        
        if isinstance(store, MemoryConfig):
            config = store
            store = None
        
        self.store = store or InMemoryMemoryStore()
        self.config = config or {}

    async def add_memory(
        self,
        content: str,
        memory_type: MemoryType = MemoryType.CONTEXT,
        namespace: str = "global",
        agent_id: str = "unknown",
        metadata: Optional[dict[str, Any]] = None,
        tags: Optional[list[str]] = None,
        importance: float = 1.0,
    ) -> str:
        """Add a new memory entry."""
        import uuid
        entry = MemoryEntry(
            memory_id=str(uuid.uuid4()),
            memory_type=memory_type,
            content=content,
            namespace=namespace,
            agent_id=agent_id,
            metadata=metadata or {},
            tags=tags or [],
            importance=importance,
        )
        return await self.store.add(entry)

    async def add_fact(
        self,
        content: str,
        namespace: str = "global",
        agent_id: str = "unknown",
        tags: Optional[list[str]] = None,
        importance: float = 1.0,
    ) -> str:
        """Add a semantic fact."""
        return await self.add_memory(
            content=content,
            memory_type=MemoryType.SEMANTIC,
            namespace=namespace,
            agent_id=agent_id,
            tags=tags or [],
            importance=importance,
        )

    async def add_episode(
        self,
        content: str,
        namespace: str = "global",
        agent_id: str = "unknown",
        tags: Optional[list[str]] = None,
        importance: float = 1.0,
    ) -> str:
        """Add an episodic memory."""
        return await self.add_memory(
            content=content,
            memory_type=MemoryType.EPISODIC,
            namespace=namespace,
            agent_id=agent_id,
            tags=tags or [],
            importance=importance,
        )

    async def get_memory(self, memory_id: str) -> Optional[MemoryEntry]:
        """Get a memory entry by ID."""
        return await self.store.get(memory_id)

    async def search(self, query: str, **kwargs) -> list[MemoryEntry]:
        """Search for memory entries (alias for search_memory)."""
        return await self.search_memory(query, **kwargs)

    async def search_memory(
        self,
        query: str,
        namespace: str = "global",
        memory_type: Optional[MemoryType] = None,
        limit: int = 10,
        min_importance: float = 0.0,
    ) -> list[MemoryEntry]:
        """Search for memory entries."""
        return await self.store.search(
            query=query,
            namespace=namespace,
            memory_type=memory_type,
            limit=limit,
            min_importance=min_importance,
        )

    async def add_conversation(
        self,
        messages: list[dict[str, Any]],
        namespace: str = "global",
        agent_id: str = "unknown",
    ) -> str:
        """Add a conversation as an episodic memory."""
        import json
        # Convert ChatMessage objects to dict if needed
        serializable_messages = []
        for msg in messages:
            if hasattr(msg, 'to_dict'):
                serializable_messages.append(msg.to_dict())
            elif hasattr(msg, '__dict__'):
                serializable_messages.append(msg.__dict__)
            elif isinstance(msg, dict):
                serializable_messages.append(msg)
            else:
                serializable_messages.append({"content": str(msg)})
        content = json.dumps(serializable_messages, indent=2)
        return await self.add_episode(
            content=content,
            namespace=namespace,
            agent_id=agent_id,
            tags=["conversation"],
        )

    async def list_memories(
        self,
        namespace: str = "global",
        memory_type: Optional[MemoryType] = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[MemoryEntry]:
        """List memory entries."""
        return await self.store.list_entries(
            namespace=namespace,
            memory_type=memory_type,
            limit=limit,
            offset=offset,
        )

    async def update_memory(self, entry: MemoryEntry) -> bool:
        """Update a memory entry."""
        return await self.store.update(entry)

    async def delete_memory(self, memory_id: str) -> bool:
        """Delete a memory entry."""
        return await self.store.delete(memory_id)

    async def get_stats(self, namespace: str = "global") -> dict[str, Any]:
        """Get memory statistics for a namespace."""
        count = await self.store.count(namespace)
        entries = await self.store.list_entries(namespace=namespace, limit=count)
        by_type: dict[str, int] = {}
        for entry in entries:
            by_type[entry.memory_type.value] = by_type.get(entry.memory_type.value, 0) + 1
        return {
            "namespace": namespace,
            "total_entries": count,
            "by_type": by_type,
        }