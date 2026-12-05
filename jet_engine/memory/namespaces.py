"""Memory Namespaces - Isolated memory spaces for agents."""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Optional

from .base import MemoryStore, MemoryEntry, MemoryType
from ..telemetry import trace_event


@dataclass
class NamespaceConfig:
    """Configuration for a memory namespace."""
    name: str
    owner_agent: str  # Agent ID that owns this namespace
    max_entries: int = 10000
    max_size_mb: int = 100
    ttl_days: Optional[int] = None  # None = no expiration
    shared_with: list[str] = field(default_factory=list)  # Agent IDs with read access
    write_access: list[str] = field(default_factory=list)  # Agent IDs with write access
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class NamespaceStats:
    """Statistics for a namespace."""
    name: str
    entry_count: int
    size_bytes: int
    oldest_entry: Optional[datetime]
    newest_entry: Optional[datetime]
    by_type: dict[str, int]


class NamespaceManager:
    """Manages memory namespaces for agent isolation and sharing."""
    
    def __init__(self, base_store: MemoryStore):
        self.base_store = base_store
        self._namespaces: dict[str, NamespaceConfig] = {}
        self._namespace_stores: dict[str, MemoryStore] = {}
        self._default_namespace = "global"
        
        # Create default global namespace
        self._namespaces[self._default_namespace] = NamespaceConfig(
            name=self._default_namespace,
            owner_agent="system",
            shared_with=["*"],
            write_access=["*"],
        )
        self._namespace_stores[self._default_namespace] = base_store
    
    def create_namespace(
        self,
        name: str,
        owner_agent: str,
        max_entries: int = 10000,
        max_size_mb: int = 100,
        ttl_days: Optional[int] = None,
        shared_with: Optional[list[str]] = None,
        write_access: Optional[list[str]] = None,
    ) -> NamespaceConfig:
        """Create a new namespace."""
        if name in self._namespaces:
            raise ValueError(f"Namespace '{name}' already exists")
        
        config = NamespaceConfig(
            name=name,
            owner_agent=owner_agent,
            max_entries=max_entries,
            max_size_mb=max_size_mb,
            ttl_days=ttl_days,
            shared_with=shared_with or [],
            write_access=write_access or [owner_agent],
        )
        
        self._namespaces[name] = config
        # Create isolated store for this namespace
        self._namespace_stores[name] = self._create_namespaced_store(name)
        
        trace_event("namespace_created", name=name, owner=owner_agent)
        return config
    
    def _create_namespaced_store(self, namespace: str) -> MemoryStore:
        """Create a store that prefixes all keys with namespace."""
        return NamespacedStore(self.base_store, namespace)
    
    def get_namespace(self, name: str) -> Optional[NamespaceConfig]:
        """Get namespace configuration."""
        return self._namespaces.get(name)
    
    def get_store(self, namespace: str) -> Optional[MemoryStore]:
        """Get the store for a namespace."""
        return self._namespace_stores.get(namespace)
    
    def get_agent_namespace(self, agent_id: str) -> str:
        """Get the default namespace for an agent."""
        return f"agent:{agent_id}"
    
    def ensure_agent_namespace(self, agent_id: str) -> NamespaceConfig:
        """Ensure agent has a namespace, create if needed."""
        namespace = self.get_agent_namespace(agent_id)
        if namespace not in self._namespaces:
            self.create_namespace(
                name=namespace,
                owner_agent=agent_id,
                shared_with=[],  # Private by default
                write_access=[agent_id],
            )
        return self._namespaces[namespace]
    
    def list_namespaces(self, agent_id: Optional[str] = None) -> list[NamespaceConfig]:
        """List namespaces, optionally filtered by agent access."""
        if agent_id is None:
            return list(self._namespaces.values())
        
        accessible = []
        for ns in self._namespaces.values():
            if self._can_access(agent_id, ns):
                accessible.append(ns)
        return accessible
    
    def _can_access(self, agent_id: str, namespace: NamespaceConfig) -> bool:
        """Check if agent can read namespace."""
        if "*" in namespace.shared_with:
            return True
        if agent_id == namespace.owner_agent:
            return True
        if agent_id in namespace.shared_with:
            return True
        return False
    
    def _can_write(self, agent_id: str, namespace: NamespaceConfig) -> bool:
        """Check if agent can write to namespace."""
        if "*" in namespace.write_access:
            return True
        if agent_id == namespace.owner_agent:
            return True
        if agent_id in namespace.write_access:
            return True
        return False
    
    def grant_access(self, namespace: str, agent_id: str, write: bool = False) -> bool:
        """Grant access to a namespace."""
        ns = self._namespaces.get(namespace)
        if not ns:
            return False
        
        if write:
            if agent_id not in ns.write_access:
                ns.write_access.append(agent_id)
        if agent_id not in ns.shared_with:
            ns.shared_with.append(agent_id)
        
        trace_event("namespace_access_granted", namespace=namespace, agent=agent_id, write=write)
        return True
    
    def revoke_access(self, namespace: str, agent_id: str, write: bool = False) -> bool:
        """Revoke access to a namespace."""
        ns = self._namespaces.get(namespace)
        if not ns:
            return False
        
        if write and agent_id in ns.write_access:
            ns.write_access.remove(agent_id)
        if agent_id in ns.shared_with:
            ns.shared_with.remove(agent_id)
        
        trace_event("namespace_access_revoked", namespace=namespace, agent=agent_id, write=write)
        return True
    
    async def get_stats(self, namespace: str) -> Optional[NamespaceStats]:
        """Get statistics for a namespace."""
        store = self._namespace_stores.get(namespace)
        if not store:
            return None
        
        # This would need store-specific implementation
        # For now, return basic info
        ns = self._namespaces.get(namespace)
        if not ns:
            return None
        
        return NamespaceStats(
            name=namespace,
            entry_count=0,  # Would need to query store
            size_bytes=0,
            oldest_entry=None,
            newest_entry=None,
            by_type={},
        )
    
    def delete_namespace(self, namespace: str, force: bool = False) -> bool:
        """Delete a namespace."""
        if namespace == self._default_namespace and not force:
            raise ValueError("Cannot delete default namespace")
        
        ns = self._namespaces.get(namespace)
        if not ns:
            return False
        
        # Clear all entries in namespace
        store = self._namespace_stores.get(namespace)
        if store:
            # This would need async, but we're in sync method
            pass
        
        del self._namespaces[namespace]
        del self._namespace_stores[namespace]
        
        trace_event("namespace_deleted", name=namespace)
        return True


class NamespacedStore(MemoryStore):
    """Wrapper that prefixes all keys with namespace."""
    
    def __init__(self, base_store: MemoryStore, namespace: str):
        self.base_store = base_store
        self.namespace = namespace
        self._prefix = f"{namespace}:"
    
    def _prefixed_id(self, memory_id: str) -> str:
        if memory_id.startswith(self._prefix):
            return memory_id
        return f"{self._prefix}{memory_id}"
    
    def _unprefixed_id(self, memory_id: str) -> str:
        if memory_id.startswith(self._prefix):
            return memory_id[len(self._prefix):]
        return memory_id
    
    async def add(self, entry: MemoryEntry) -> None:
        entry.memory_id = self._prefixed_id(entry.memory_id)
        await self.base_store.add(entry)
    
    async def get(self, memory_id: str) -> Optional[MemoryEntry]:
        prefixed = self._prefixed_id(memory_id)
        entry = await self.base_store.get(prefixed)
        if entry:
            entry.memory_id = self._unprefixed_id(entry.memory_id)
        return entry
    
    async def search(
        self,
        query: str,
        memory_type: Optional[MemoryType] = None,
        limit: int = 10,
    ) -> list[MemoryEntry]:
        # Note: This searches base store, so results may include other namespaces
        # A proper implementation would filter by namespace prefix
        results = await self.base_store.search(query, memory_type, limit * 2)
        
        filtered = []
        for entry in results:
            if entry.memory_id.startswith(self._prefix):
                entry.memory_id = self._unprefixed_id(entry.memory_id)
                filtered.append(entry)
                if len(filtered) >= limit:
                    break
        
        return filtered
    
    async def delete(self, memory_id: str) -> bool:
        prefixed = self._prefixed_id(memory_id)
        return await self.base_store.delete(prefixed)
    
    async def clear(self, memory_type: Optional[MemoryType] = None) -> int:
        # Clear only entries in this namespace
        # This is a simplified implementation
        all_entries = await self.base_store.search("", memory_type, 10000)
        count = 0
        for entry in all_entries:
            if entry.memory_id.startswith(self._prefix):
                await self.base_store.delete(entry.memory_id)
                count += 1
        return count