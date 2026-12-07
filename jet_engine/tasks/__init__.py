"""JET ENGINE Background Task Manager.

Provides persistent task execution, checkpointing, and resumption.
"""

from .checkpoint import (
    CheckpointConfig,
    CheckpointManager,
    CheckpointStore,
    FileCheckpointStore,
    SQLiteCheckpointStore,
    create_checkpoint_manager,
)
from .history import TaskEvent, TaskHistory, create_task_history
from .idempotency import (
    IdempotencyKeyManager,
    IdempotencyRecord,
    IdempotencyStore,
    MemoryIdempotencyStore,
    idempotent,
)
from .manager import TaskManager, WorkerConfig, create_task_manager, get_task_manager
from .record import TaskPriority, TaskRecord, TaskState
from .resumption import (
    CompensatingResumptionHandler,
    DefaultResumptionHandler,
    IdempotentResumptionHandler,
    OperationRecord,
    ResumptionHandler,
    ResumptionStrategy,
    create_resumption_handler,
)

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
