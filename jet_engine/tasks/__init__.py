"""JET ENGINE Background Task Manager.

Provides persistent task execution, checkpointing, and resumption.
"""

from .record import TaskRecord, TaskState, TaskPriority
from .manager import TaskManager, WorkerConfig, create_task_manager, get_task_manager
from .checkpoint import (
    CheckpointStore,
    FileCheckpointStore,
    SQLiteCheckpointStore,
    CheckpointConfig,
    CheckpointManager,
    create_checkpoint_manager,
)
from .resumption import (
    ResumptionStrategy,
    ResumptionHandler,
    DefaultResumptionHandler,
    IdempotentResumptionHandler,
    CompensatingResumptionHandler,
    OperationRecord,
    create_resumption_handler,
)
from .idempotency import (
    IdempotencyStore,
    MemoryIdempotencyStore,
    IdempotencyKeyManager,
    IdempotencyRecord,
    idempotent,
)
from .history import TaskHistory, TaskEvent, create_task_history

__all__ = [
    # Record
    "TaskRecord",
    "TaskState",
    "TaskPriority",
    # Manager
    "TaskManager",
    "WorkerConfig",
    "create_task_manager",
    "get_task_manager",
    # Checkpoint
    "CheckpointStore",
    "FileCheckpointStore",
    "SQLiteCheckpointStore",
    "CheckpointConfig",
    "CheckpointManager",
    "create_checkpoint_manager",
    # Resumption
    "ResumptionStrategy",
    "ResumptionHandler",
    "DefaultResumptionHandler",
    "IdempotentResumptionHandler",
    "CompensatingResumptionHandler",
    "OperationRecord",
    "create_resumption_handler",
    # Idempotency
    "IdempotencyStore",
    "MemoryIdempotencyStore",
    "IdempotencyKeyManager",
    "IdempotencyRecord",
    "idempotent",
    # History
    "TaskHistory",
    "TaskEvent",
    "create_task_history",
]