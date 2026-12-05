"""Resumption Strategy - Safe task resumption after interruption."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any, Callable, Optional

from .record import TaskRecord, TaskState
from ..telemetry import trace_event


class ResumptionStrategy(Enum):
    """Strategy for resuming tasks."""
    RESTART = "restart"  # Restart from beginning
    CHECKPOINT = "checkpoint"  # Resume from last checkpoint
    IDEMPOTENT = "idempotent"  # Skip completed idempotent operations
    COMPENSATE = "compensate"  # Run compensation actions then resume


@dataclass
class OperationRecord:
    """Record of an executed operation."""
    operation_id: str
    operation_type: str  # e.g., "api_call", "db_write", "file_write"
    idempotency_key: Optional[str] = None
    input_data: dict[str, Any] = field(default_factory=dict)
    output_data: dict[str, Any] = field(default_factory=dict)
    completed: bool = False
    completed_at: Optional[datetime] = None
    compensation_action: Optional[str] = None  # How to undo
    compensation_data: dict[str, Any] = field(default_factory=dict)


class ResumptionHandler(ABC):
    """Abstract handler for task resumption."""
    
    @abstractmethod
    async def can_resume(self, task: TaskRecord) -> bool:
        """Check if task can be resumed."""
        pass
    
    @abstractmethod
    async def prepare_resume(self, task: TaskRecord) -> dict[str, Any]:
        """Prepare context for resumption. Returns state to restore."""
        pass
    
    @abstractmethod
    async def compensate(self, task: TaskRecord, operations: list[OperationRecord]) -> bool:
        """Run compensation for completed operations. Returns success."""
        pass


class DefaultResumptionHandler(ResumptionHandler):
    """Default resumption handler using checkpoints."""
    
    def __init__(self, checkpoint_manager=None):
        self.checkpoint_manager = checkpoint_manager
    
    async def can_resume(self, task: TaskRecord) -> bool:
        """Check if task has checkpoint data."""
        if not task.checkpoint_data:
            # Try to load from checkpoint manager
            if self.checkpoint_manager:
                checkpoint = await self.checkpoint_manager.load_checkpoint(task.task_id)
                if checkpoint:
                    task.checkpoint_data = checkpoint
                    return True
            return False
        return True
    
    async def prepare_resume(self, task: TaskRecord) -> dict[str, Any]:
        """Prepare resumption context."""
        return {
            "checkpoint_data": task.checkpoint_data,
            "resume_from_checkpoint": True,
            "original_args": task.args,
            "original_kwargs": task.kwargs,
        }
    
    async def compensate(self, task: TaskRecord, operations: list[OperationRecord]) -> bool:
        """Run compensation actions in reverse order."""
        for op in reversed(operations):
            if op.compensation_action and op.completed:
                try:
                    # Would execute compensation action
                    trace_event("compensation_executed", 
                               task_id=task.task_id, 
                               operation=op.operation_id)
                except Exception as e:
                    trace_event("compensation_failed",
                               task_id=task.task_id,
                               operation=op.operation_id,
                               error=str(e))
                    return False
        return True


class IdempotentResumptionHandler(ResumptionHandler):
    """Resumption handler for idempotent operations."""
    
    def __init__(self, idempotency_store=None):
        self.idempotency_store = idempotency_store
        self._completed_operations: dict[str, OperationRecord] = {}
    
    async def can_resume(self, task: TaskRecord) -> bool:
        """Always can resume - will skip completed operations."""
        return True
    
    async def prepare_resume(self, task: TaskRecord) -> dict[str, Any]:
        """Get completed operations from idempotency store."""
        completed = {}
        
        if self.idempotency_store:
            # Load from store
            pass
        
        # Also check task's checkpoint data
        for op_id, op_data in task.checkpoint_data.get("operations", {}).items():
            if op_data.get("completed"):
                completed[op_id] = op_data
        
        return {
            "completed_operations": completed,
            "skip_completed": True,
        }
    
    async def compensate(self, task: TaskRecord, operations: list[OperationRecord]) -> bool:
        """No compensation needed for idempotent operations."""
        return True
    
    def record_operation(self, operation: OperationRecord) -> None:
        """Record a completed operation."""
        self._completed_operations[operation.operation_id] = operation
        
        if self.idempotency_store and operation.idempotency_key:
            # Store in persistence
            pass


class CompensatingResumptionHandler(ResumptionHandler):
    """Resumption handler with full compensation support."""
    
    def __init__(self):
        self._operations: list[OperationRecord] = []
    
    async def can_resume(self, task: TaskRecord) -> bool:
        return True
    
    async def prepare_resume(self, task: TaskRecord) -> dict[str, Any]:
        return {
            "operations": task.checkpoint_data.get("operations", []),
            "resume_point": task.checkpoint_data.get("resume_point"),
        }
    
    async def compensate(self, task: TaskRecord, operations: list[OperationRecord]) -> bool:
        """Execute compensation actions in reverse order."""
        success = True
        
        for op in reversed(operations):
            if op.compensation_action and op.completed:
                try:
                    # Execute compensation
                    trace_event("compensation_started",
                               task_id=task.task_id,
                               operation=op.operation_id)
                    
                    # Would call the compensation action here
                    # For now, just log
                    
                    trace_event("compensation_completed",
                               task_id=task.task_id,
                               operation=op.operation_id)
                    
                except Exception as e:
                    trace_event("compensation_failed",
                               task_id=task.task_id,
                               operation=op.operation_id,
                               error=str(e))
                    success = False
        
        return success
    
    def add_operation(self, operation: OperationRecord) -> None:
        """Add an operation to track."""
        self._operations.append(operation)
    
    def mark_completed(self, operation_id: str, output: dict[str, Any]) -> None:
        """Mark an operation as completed."""
        for op in self._operations:
            if op.operation_id == operation_id:
                op.completed = True
                op.completed_at = datetime.utcnow()
                op.output_data = output
                break


def create_resumption_handler(
    strategy: ResumptionStrategy,
    **kwargs,
) -> ResumptionHandler:
    """Factory to create resumption handler."""
    if strategy == ResumptionStrategy.CHECKPOINT:
        return DefaultResumptionHandler(**kwargs)
    elif strategy == ResumptionStrategy.IDEMPOTENT:
        return IdempotentResumptionHandler(**kwargs)
    elif strategy == ResumptionStrategy.COMPENSATE:
        return CompensatingResumptionHandler(**kwargs)
    else:
        # RESTART - no special handler needed
        return None