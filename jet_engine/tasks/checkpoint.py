"""Checkpoint Manager - Manages task checkpoints and state persistence."""

from __future__ import annotations

import asyncio
import json
import pickle
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Optional

from .record import TaskRecord
from ..telemetry import trace_event


class CheckpointStore(ABC):
    """Abstract checkpoint store."""
    
    @abstractmethod
    async def save_checkpoint(self, task_id: str, data: dict[str, Any]) -> None:
        pass
    
    @abstractmethod
    async def load_checkpoint(self, task_id: str) -> Optional[dict[str, Any]]:
        pass
    
    @abstractmethod
    async def delete_checkpoint(self, task_id: str) -> bool:
        pass
    
    @abstractmethod
    async def list_checkpoints(self) -> list[str]:
        pass


class FileCheckpointStore(CheckpointStore):
    """File-based checkpoint store."""
    
    def __init__(self, directory: str = "./checkpoints"):
        self.directory = Path(directory)
        self.directory.mkdir(parents=True, exist_ok=True)
    
    def _checkpoint_path(self, task_id: str) -> Path:
        return self.directory / f"{task_id}.checkpoint"
    
    async def save_checkpoint(self, task_id: str, data: dict[str, Any]) -> None:
        path = self._checkpoint_path(task_id)
        
        # Add metadata
        checkpoint = {
            "task_id": task_id,
            "saved_at": datetime.utcnow().isoformat(),
            "data": data,
        }
        
        # Write atomically
        temp_path = path.with_suffix(".tmp")
        with open(temp_path, 'w') as f:
            json.dump(checkpoint, f)
        temp_path.replace(path)
    
    async def load_checkpoint(self, task_id: str) -> Optional[dict[str, Any]]:
        path = self._checkpoint_path(task_id)
        
        if not path.exists():
            return None
        
        with open(path) as f:
            checkpoint = json.load(f)
        
        return checkpoint.get("data")
    
    async def delete_checkpoint(self, task_id: str) -> bool:
        path = self._checkpoint_path(task_id)
        if path.exists():
            path.unlink()
            return True
        return False
    
    async def list_checkpoints(self) -> list[str]:
        return [p.stem for p in self.directory.glob("*.checkpoint")]


class SQLiteCheckpointStore(CheckpointStore):
    """SQLite-based checkpoint store."""
    
    def __init__(self, db_path: str = "./checkpoints.db"):
        self.db_path = db_path
        self._init_db()
    
    def _init_db(self) -> None:
        import sqlite3
        conn = sqlite3.connect(self.db_path)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS checkpoints (
                task_id TEXT PRIMARY KEY,
                data TEXT NOT NULL,
                saved_at TEXT NOT NULL
            )
        """)
        conn.commit()
        conn.close()
    
    async def save_checkpoint(self, task_id: str, data: dict[str, Any]) -> None:
        import sqlite3
        conn = sqlite3.connect(self.db_path)
        conn.execute(
            "INSERT OR REPLACE INTO checkpoints (task_id, data, saved_at) VALUES (?, ?, ?)",
            (task_id, json.dumps(data), datetime.utcnow().isoformat())
        )
        conn.commit()
        conn.close()
    
    async def load_checkpoint(self, task_id: str) -> Optional[dict[str, Any]]:
        import sqlite3
        conn = sqlite3.connect(self.db_path)
        cursor = conn.execute(
            "SELECT data FROM checkpoints WHERE task_id = ?",
            (task_id,)
        )
        row = cursor.fetchone()
        conn.close()
        
        if row:
            return json.loads(row[0])
        return None
    
    async def delete_checkpoint(self, task_id: str) -> bool:
        import sqlite3
        conn = sqlite3.connect(self.db_path)
        cursor = conn.execute("DELETE FROM checkpoints WHERE task_id = ?", (task_id,))
        conn.commit()
        deleted = cursor.rowcount > 0
        conn.close()
        return deleted
    
    async def list_checkpoints(self) -> list[str]:
        import sqlite3
        conn = sqlite3.connect(self.db_path)
        cursor = conn.execute("SELECT task_id FROM checkpoints")
        rows = cursor.fetchall()
        conn.close()
        return [row[0] for row in rows]


@dataclass
class CheckpointConfig:
    """Configuration for checkpointing."""
    enabled: bool = True
    interval_seconds: float = 30.0
    max_checkpoints: int = 100
    store: Optional[CheckpointStore] = None
    auto_cleanup: bool = True


class CheckpointManager:
    """Manages task checkpoints."""
    
    def __init__(self, config: CheckpointConfig):
        self.config = config
        self._checkpoint_tasks: dict[str, asyncio.Task] = {}
    
    async def start_checkpointing(self, task: TaskRecord, checkpoint_fn) -> None:
        """Start periodic checkpointing for a task."""
        if not self.config.enabled or not self.config.store:
            return
        
        if task.task_id in self._checkpoint_tasks:
            return
        
        async def checkpoint_loop():
            while True:
                try:
                    await asyncio.sleep(self.config.interval_seconds)
                    
                    # Get checkpoint data from task
                    data = checkpoint_fn()
                    if data:
                        await self.save_checkpoint(task.task_id, data)
                        task.last_checkpoint = datetime.utcnow()
                        
                except asyncio.CancelledError:
                    break
                except Exception as e:
                    trace_event("checkpoint_error", task_id=task.task_id, error=str(e))
        
        self._checkpoint_tasks[task.task_id] = asyncio.create_task(checkpoint_loop())
    
    async def stop_checkpointing(self, task_id: str) -> None:
        """Stop checkpointing for a task."""
        task = self._checkpoint_tasks.pop(task_id, None)
        if task:
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass
    
    async def save_checkpoint(self, task_id: str, data: dict[str, Any]) -> None:
        """Save a checkpoint."""
        if not self.config.store:
            return
        
        await self.config.store.save_checkpoint(task_id, data)
        
        # Cleanup old checkpoints
        if self.config.auto_cleanup:
            await self._cleanup_old_checkpoints()
    
    async def load_checkpoint(self, task_id: str) -> Optional[dict[str, Any]]:
        """Load a checkpoint."""
        if not self.config.store:
            return None
        
        return await self.config.store.load_checkpoint(task_id)
    
    async def resume_from_checkpoint(self, task: TaskRecord) -> bool:
        """Resume task from checkpoint."""
        if not self.config.store:
            return False
        
        checkpoint_data = await self.load_checkpoint(task.task_id)
        if not checkpoint_data:
            return False
        
        # Restore task state from checkpoint
        task.checkpoint_data = checkpoint_data
        task.state = "running"  # Will be set to RUNNING when execution starts
        
        trace_event("task_resumed_from_checkpoint", task_id=task.task_id)
        return True
    
    async def _cleanup_old_checkpoints(self) -> None:
        """Remove old checkpoints if over limit."""
        if not self.config.store:
            return
        
        checkpoints = await self.config.store.list_checkpoints()
        if len(checkpoints) > self.config.max_checkpoints:
            # Sort by date (would need to load each to get date)
            # For simplicity, just delete oldest
            to_delete = checkpoints[:len(checkpoints) - self.config.max_checkpoints]
            for task_id in to_delete:
                await self.config.store.delete_checkpoint(task_id)
    
    def get_stats(self) -> dict[str, Any]:
        """Get checkpoint manager stats."""
        return {
            "enabled": self.config.enabled,
            "interval_seconds": self.config.interval_seconds,
            "max_checkpoints": self.config.max_checkpoints,
            "active_checkpoints": len(self._checkpoint_tasks),
        }


async def create_checkpoint_manager(
    store: Optional[CheckpointStore] = None,
    interval_seconds: float = 30.0,
) -> CheckpointManager:
    """Factory to create checkpoint manager."""
    config = CheckpointConfig(
        store=store or FileCheckpointStore(),
        interval_seconds=interval_seconds,
    )
    return CheckpointManager(config)