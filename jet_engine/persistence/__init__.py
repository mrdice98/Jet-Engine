"""JET ENGINE persistence layer.

Provides state persistence for agents, sessions, and configurations.
"""

from __future__ import annotations

import json
import os
import sqlite3
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Optional

from ..telemetry import trace_event


@dataclass
class PersistenceConfig:
    """Configuration for persistence."""

    backend: str = "sqlite"  # sqlite, file, memory
    path: str = "./data/jet_engine.db"
    auto_migrate: bool = True


class PersistenceBackend(ABC):
    """Abstract persistence backend."""

    @abstractmethod
    async def initialize(self) -> None:
        pass

    @abstractmethod
    async def save(self, key: str, value: Any, collection: str = "default") -> None:
        pass

    @abstractmethod
    async def load(self, key: str, collection: str = "default") -> Optional[Any]:
        pass

    @abstractmethod
    async def delete(self, key: str, collection: str = "default") -> bool:
        pass

    @abstractmethod
    async def list_keys(self, collection: str = "default", prefix: str = "") -> list[str]:
        pass

    @abstractmethod
    async def close(self) -> None:
        pass


class SQLiteBackend(PersistenceBackend):
    """SQLite persistence backend."""

    def __init__(self, path: str):
        self.path = path
        self._conn: Optional[sqlite3.Connection] = None

    async def initialize(self) -> None:
        Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(self.path, check_same_thread=False)
        self._conn.execute("""
            CREATE TABLE IF NOT EXISTS kv_store (
                collection TEXT NOT NULL,
                key TEXT NOT NULL,
                value TEXT NOT NULL,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                PRIMARY KEY (collection, key)
            )
        """)
        self._conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_collection ON kv_store(collection)
        """)
        self._conn.commit()

    async def save(self, key: str, value: Any, collection: str = "default") -> None:
        if not self._conn:
            await self.initialize()
        value_json = json.dumps(value, default=str)
        self._conn.execute(
            "INSERT OR REPLACE INTO kv_store (collection, key, value, updated_at) VALUES (?, ?, ?, ?)",
            (collection, key, value_json, datetime.utcnow().isoformat()),
        )
        self._conn.commit()

    async def load(self, key: str, collection: str = "default") -> Optional[Any]:
        if not self._conn:
            await self.initialize()
        cursor = self._conn.execute(
            "SELECT value FROM kv_store WHERE collection = ? AND key = ?",
            (collection, key),
        )
        row = cursor.fetchone()
        if row:
            return json.loads(row[0])
        return None

    async def delete(self, key: str, collection: str = "default") -> bool:
        if not self._conn:
            await self.initialize()
        cursor = self._conn.execute(
            "DELETE FROM kv_store WHERE collection = ? AND key = ?",
            (collection, key),
        )
        self._conn.commit()
        return cursor.rowcount > 0

    async def list_keys(self, collection: str = "default", prefix: str = "") -> list[str]:
        if not self._conn:
            await self.initialize()
        if prefix:
            cursor = self._conn.execute(
                "SELECT key FROM kv_store WHERE collection = ? AND key LIKE ?",
                (collection, f"{prefix}%"),
            )
        else:
            cursor = self._conn.execute(
                "SELECT key FROM kv_store WHERE collection = ?",
                (collection,),
            )
        return [row[0] for row in cursor.fetchall()]

    async def close(self) -> None:
        if self._conn:
            self._conn.close()
            self._conn = None


class FileBackend(PersistenceBackend):
    """File-based persistence backend."""

    def __init__(self, base_path: str):
        self.base_path = Path(base_path)
        self.base_path.mkdir(parents=True, exist_ok=True)

    def _file_path(self, collection: str, key: str) -> Path:
        collection_dir = self.base_path / collection
        collection_dir.mkdir(parents=True, exist_ok=True)
        return collection_dir / f"{key}.json"

    async def initialize(self) -> None:
        pass

    async def save(self, key: str, value: Any, collection: str = "default") -> None:
        path = self._file_path(collection, key)
        with open(path, "w") as f:
            json.dump(value, f, default=str)

    async def load(self, key: str, collection: str = "default") -> Optional[Any]:
        path = self._file_path(collection, key)
        if not path.exists():
            return None
        with open(path, "r") as f:
            return json.load(f)

    async def delete(self, key: str, collection: str = "default") -> bool:
        path = self._file_path(collection, key)
        if path.exists():
            path.unlink()
            return True
        return False

    async def list_keys(self, collection: str = "default", prefix: str = "") -> list[str]:
        collection_dir = self.base_path / collection
        if not collection_dir.exists():
            return []
        if prefix:
            return [f.stem for f in collection_dir.glob(f"{prefix}*.json")]
        return [f.stem for f in collection_dir.glob("*.json")]

    async def close(self) -> None:
        pass


class MemoryBackend(PersistenceBackend):
    """In-memory persistence backend."""

    def __init__(self):
        self._data: dict[str, dict[str, Any]] = {}

    async def initialize(self) -> None:
        pass

    async def save(self, key: str, value: Any, collection: str = "default") -> None:
        if collection not in self._data:
            self._data[collection] = {}
        self._data[collection][key] = value

    async def load(self, key: str, collection: str = "default") -> Optional[Any]:
        return self._data.get(collection, {}).get(key)

    async def delete(self, key: str, collection: str = "default") -> bool:
        if collection in self._data and key in self._data[collection]:
            del self._data[collection][key]
            return True
        return False

    async def list_keys(self, collection: str = "default", prefix: str = "") -> list[str]:
        keys = list(self._data.get(collection, {}).keys())
        if prefix:
            keys = [k for k in keys if k.startswith(prefix)]
        return keys

    async def close(self) -> None:
        self._data.clear()


class PersistenceManager:
    """Manages persistence operations."""

    def __init__(self, config: Optional[PersistenceConfig] = None):
        self.config = config or PersistenceConfig()
        self._backend: Optional[PersistenceBackend] = None

    async def initialize(self) -> None:
        """Initialize the persistence backend."""
        if self.config.backend == "sqlite":
            self._backend = SQLiteBackend(self.config.path)
        elif self.config.backend == "file":
            self._backend = FileBackend(self.config.path)
        elif self.config.backend == "memory":
            self._backend = MemoryBackend()
        else:
            raise ValueError(f"Unknown backend: {self.config.backend}")

        await self._backend.initialize()
        trace_event("persistence.initialized", backend=self.config.backend)

    async def save(self, key: str, value: Any, collection: str = "default") -> None:
        """Save a value."""
        if not self._backend:
            await self.initialize()
        await self._backend.save(key, value, collection)

    async def load(self, key: str, collection: str = "default") -> Optional[Any]:
        """Load a value."""
        if not self._backend:
            await self.initialize()
        return await self._backend.load(key, collection)

    async def delete(self, key: str, collection: str = "default") -> bool:
        """Delete a value."""
        if not self._backend:
            await self.initialize()
        return await self._backend.delete(key, collection)

    async def list_keys(self, collection: str = "default", prefix: str = "") -> list[str]:
        """List keys."""
        if not self._backend:
            await self.initialize()
        return await self._backend.list_keys(collection, prefix)

    async def close(self) -> None:
        """Close the backend."""
        if self._backend:
            await self._backend.close()
            self._backend = None

    # Convenience methods for common types
    async def save_agent_state(self, agent_id: str, state: dict[str, Any]) -> None:
        """Save agent state."""
        await self.save(f"agent:{agent_id}", state, "agents")

    async def load_agent_state(self, agent_id: str) -> Optional[dict[str, Any]]:
        """Load agent state."""
        return await self.load(f"agent:{agent_id}", "agents")

    async def save_session(self, session_id: str, session_data: dict[str, Any]) -> None:
        """Save session data."""
        await self.save(f"session:{session_id}", session_data, "sessions")

    async def load_session(self, session_id: str) -> Optional[dict[str, Any]]:
        """Load session data."""
        return await self.load(f"session:{session_id}", "sessions")

    async def save_config(self, config_id: str, config: dict[str, Any]) -> None:
        """Save configuration."""
        await self.save(f"config:{config_id}", config, "configs")

    async def load_config(self, config_id: str) -> Optional[dict[str, Any]]:
        """Load configuration."""
        return await self.load(f"config:{config_id}", "configs")


__all__ = [
    "PersistenceConfig",
    "PersistenceBackend",
    "SQLiteBackend",
    "FileBackend",
    "MemoryBackend",
    "PersistenceManager",
]