"""Task Record - Persistent task state and history."""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any, Optional


class TaskState(Enum):
    """Task execution state."""
    CREATED = "created"
    QUEUED = "queued"
    RUNNING = "running"
    PAUSED = "paused"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"
    RETRYING = "retrying"


class TaskPriority(Enum):
    """Task priority levels."""
    LOW = 0
    NORMAL = 50
    HIGH = 100
    CRITICAL = 200


@dataclass
class TaskRecord:
    """Persistent task record."""
    
    task_id: str
    name: str
    agent_id: str
    session_id: str
    
    # Task definition
    function: str  # Module:function or serialized callable
    args: tuple = field(default_factory=tuple)
    kwargs: dict[str, Any] = field(default_factory=dict)
    
    # Execution state
    state: TaskState = TaskState.CREATED
    priority: TaskPriority = TaskPriority.NORMAL
    
    # Progress
    progress: float = 0.0  # 0.0 to 1.0
    progress_message: str = ""
    
    # Results
    result: Any = None
    error: Optional[str] = None
    error_traceback: Optional[str] = None
    
    # Retry policy
    max_retries: int = 3
    retry_count: int = 0
    retry_delay: float = 1.0  # Base delay in seconds
    retry_backoff: float = 2.0  # Exponential backoff multiplier
    
    # Checkpointing
    checkpoint_data: dict[str, Any] = field(default_factory=dict)
    last_checkpoint: Optional[datetime] = None
    checkpoint_interval: float = 30.0  # Seconds
    
    # Idempotency
    idempotency_key: Optional[str] = None
    
    # Timing
    created_at: datetime = field(default_factory=datetime.utcnow)
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    updated_at: datetime = field(default_factory=datetime.utcnow)
    
    # Metadata
    metadata: dict[str, Any] = field(default_factory=dict)
    tags: list[str] = field(default_factory=list)
    
    def to_dict(self) -> dict[str, Any]:
        """Serialize to dictionary."""
        return {
            "task_id": self.task_id,
            "name": self.name,
            "agent_id": self.agent_id,
            "session_id": self.session_id,
            "function": self.function,
            "args": self.args,
            "kwargs": self.kwargs,
            "state": self.state.value,
            "priority": self.priority.value,
            "progress": self.progress,
            "progress_message": self.progress_message,
            "result": self.result,
            "error": self.error,
            "error_traceback": self.error_traceback,
            "max_retries": self.max_retries,
            "retry_count": self.retry_count,
            "retry_delay": self.retry_delay,
            "retry_backoff": self.retry_backoff,
            "checkpoint_data": self.checkpoint_data,
            "last_checkpoint": self.last_checkpoint.isoformat() if self.last_checkpoint else None,
            "checkpoint_interval": self.checkpoint_interval,
            "idempotency_key": self.idempotency_key,
            "created_at": self.created_at.isoformat(),
            "started_at": self.started_at.isoformat() if self.started_at else None,
            "completed_at": self.completed_at.isoformat() if self.completed_at else None,
            "updated_at": self.updated_at.isoformat(),
            "metadata": self.metadata,
            "tags": self.tags,
        }
    
    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> TaskRecord:
        """Deserialize from dictionary."""
        return cls(
            task_id=data["task_id"],
            name=data["name"],
            agent_id=data["agent_id"],
            session_id=data["session_id"],
            function=data["function"],
            args=tuple(data.get("args", [])),
            kwargs=data.get("kwargs", {}),
            state=TaskState(data.get("state", "created")),
            priority=TaskPriority(data.get("priority", 50)),
            progress=data.get("progress", 0.0),
            progress_message=data.get("progress_message", ""),
            result=data.get("result"),
            error=data.get("error"),
            error_traceback=data.get("error_traceback"),
            max_retries=data.get("max_retries", 3),
            retry_count=data.get("retry_count", 0),
            retry_delay=data.get("retry_delay", 1.0),
            retry_backoff=data.get("retry_backoff", 2.0),
            checkpoint_data=data.get("checkpoint_data", {}),
            last_checkpoint=datetime.fromisoformat(data["last_checkpoint"]) if data.get("last_checkpoint") else None,
            checkpoint_interval=data.get("checkpoint_interval", 30.0),
            idempotency_key=data.get("idempotency_key"),
            created_at=datetime.fromisoformat(data["created_at"]),
            started_at=datetime.fromisoformat(data["started_at"]) if data.get("started_at") else None,
            completed_at=datetime.fromisoformat(data["completed_at"]) if data.get("completed_at") else None,
            updated_at=datetime.fromisoformat(data["updated_at"]),
            metadata=data.get("metadata", {}),
            tags=data.get("tags", []),
        )
    
    def can_retry(self) -> bool:
        """Check if task can be retried."""
        return (
            self.retry_count < self.max_retries and
            self.state in (TaskState.FAILED, TaskState.RETRYING)
        )
    
    def get_next_retry_delay(self) -> float:
        """Get delay before next retry."""
        return self.retry_delay * (self.retry_backoff ** self.retry_count)
    
    def is_terminal(self) -> bool:
        """Check if task is in a terminal state."""
        return self.state in (
            TaskState.COMPLETED,
            TaskState.FAILED,
            TaskState.CANCELLED,
        )
    
    def duration_seconds(self) -> Optional[float]:
        """Get task duration in seconds."""
        if self.started_at and self.completed_at:
            return (self.completed_at - self.started_at).total_seconds()
        if self.started_at:
            return (datetime.utcnow() - self.started_at).total_seconds()
        return None