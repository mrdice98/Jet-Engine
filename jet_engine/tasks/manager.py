"""Task Manager - Manages background task execution."""

from __future__ import annotations

import asyncio
import uuid
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Callable, Optional

from .record import TaskRecord, TaskState, TaskPriority
from ..telemetry import trace_event


@dataclass
class WorkerConfig:
    """Configuration for task workers."""
    max_concurrent: int = 4
    default_timeout: float = 300.0  # 5 minutes
    checkpoint_interval: float = 30.0
    enable_persistence: bool = True


class TaskManager:
    """Manages background task execution with persistence and checkpointing."""
    
    def __init__(
        self,
        config: Optional[WorkerConfig] = None,
        persistence_store=None,  # For saving task records
    ):
        self.config = config or WorkerConfig()
        self.persistence_store = persistence_store
        
        self._tasks: dict[str, TaskRecord] = {}
        self._running_tasks: dict[str, asyncio.Task] = {}
        self._queues: dict[TaskPriority, asyncio.Queue] = {
            TaskPriority.LOW: asyncio.Queue(),
            TaskPriority.NORMAL: asyncio.Queue(),
            TaskPriority.HIGH: asyncio.Queue(),
            TaskPriority.CRITICAL: asyncio.Queue(),
        }
        self._worker_semaphore = asyncio.Semaphore(self.config.max_concurrent)
        self._running = False
        self._worker_tasks: list[asyncio.Task] = []
        self._idempotency_keys: dict[str, str] = {}  # key -> task_id
    
    async def start(self) -> None:
        """Start the task manager."""
        if self._running:
            return
        
        self._running = True
        
        # Start workers for each priority
        for priority in TaskPriority:
            for i in range(self.config.max_concurrent):
                task = asyncio.create_task(self._worker(priority, f"worker-{priority.value}-{i}"))
                self._worker_tasks.append(task)
        
        trace_event("task_manager_started", workers=len(self._worker_tasks))
    
    async def stop(self, wait: bool = True) -> None:
        """Stop the task manager."""
        self._running = False
        
        if wait:
            # Wait for running tasks to complete
            for task in self._running_tasks.values():
                try:
                    await task
                except asyncio.CancelledError:
                    pass
        
        # Cancel workers
        for worker in self._worker_tasks:
            worker.cancel()
        
        for worker in self._worker_tasks:
            try:
                await worker
            except asyncio.CancelledError:
                pass
        
        self._worker_tasks.clear()
        trace_event("task_manager_stopped")
    
    def submit_task(
        self,
        name: str,
        agent_id: str,
        session_id: str,
        function: Callable,
        *args,
        priority: TaskPriority = TaskPriority.NORMAL,
        max_retries: int = 3,
        retry_delay: float = 1.0,
        retry_backoff: float = 2.0,
        idempotency_key: Optional[str] = None,
        checkpoint_interval: Optional[float] = None,
        tags: Optional[list[str]] = None,
        metadata: Optional[dict[str, Any]] = None,
        **kwargs,
    ) -> TaskRecord:
        """Submit a task for background execution."""
        
        # Check idempotency
        if idempotency_key and idempotency_key in self._idempotency_keys:
            existing_id = self._idempotency_keys[idempotency_key]
            existing_task = self._tasks.get(existing_id)
            if existing_task and not existing_task.is_terminal():
                trace_event("task_idempotent_skip", task_id=existing_id, key=idempotency_key)
                return existing_task
        
        # Get function reference
        func_ref = f"{function.__module__}:{function.__qualname__}"
        
        # Create task record
        task = TaskRecord(
            task_id=str(uuid.uuid4()),
            name=name,
            agent_id=agent_id,
            session_id=session_id,
            function=func_ref,
            args=args,
            kwargs=kwargs,
            priority=priority,
            max_retries=max_retries,
            retry_delay=retry_delay,
            retry_backoff=retry_backoff,
            idempotency_key=idempotency_key,
            checkpoint_interval=checkpoint_interval or self.config.checkpoint_interval,
            tags=tags or [],
            metadata=metadata or {},
        )
        
        # Store
        self._tasks[task.task_id] = task
        if idempotency_key:
            self._idempotency_keys[idempotency_key] = task.task_id
        
        # Queue for execution
        self._queues[priority].put_nowait(task.task_id)
        
        # Persist
        if self.config.enable_persistence and self.persistence_store:
            asyncio.create_task(self._persist_task(task))
        
        trace_event("task_submitted", task_id=task.task_id, name=name, priority=priority.name)
        return task
    
    async def _worker(self, priority: TaskPriority, worker_name: str) -> None:
        """Worker coroutine for a priority queue."""
        queue = self._queues[priority]
        
        while self._running:
            try:
                task_id = await queue.get()
                task = self._tasks.get(task_id)
                
                if not task:
                    continue
                
                if task.state in (TaskState.CANCELLED, TaskState.COMPLETED, TaskState.FAILED):
                    continue
                
                # Acquire semaphore
                async with self._worker_semaphore:
                    if not self._running:
                        break
                    
                    await self._execute_task(task)
                
            except asyncio.CancelledError:
                break
            except Exception as e:
                trace_event("worker_error", worker=worker_name, error=str(e))
                await asyncio.sleep(1)
    
    async def _execute_task(self, task: TaskRecord) -> None:
        """Execute a single task."""
        task.state = TaskState.RUNNING
        task.started_at = datetime.utcnow()
        task.updated_at = datetime.utcnow()
        
        # Persist state change
        if self.config.enable_persistence and self.persistence_store:
            await self._persist_task(task)
        
        trace_event("task_started", task_id=task.task_id, name=task.name)
        
        try:
            # Load function
            func = self._load_function(task.function)
            
            # Create checkpoint callback
            async def checkpoint(data: dict[str, Any]) -> None:
                await self._checkpoint_task(task, data)
            
            # Execute with checkpoint support
            if asyncio.iscoroutinefunction(func):
                result = await func(*task.args, checkpoint=checkpoint, **task.kwargs)
            else:
                result = await asyncio.to_thread(func, *task.args, checkpoint=checkpoint, **task.kwargs)
            
            # Success
            task.result = result
            task.state = TaskState.COMPLETED
            task.completed_at = datetime.utcnow()
            task.progress = 1.0
            task.progress_message = "Completed"
            
            trace_event("task_completed", task_id=task.task_id, name=task.name)
            
        except Exception as e:
            # Handle failure
            task.error = str(e)
            import traceback
            task.error_traceback = traceback.format_exc()
            
            if task.can_retry():
                task.state = TaskState.RETRYING
                task.retry_count += 1
                delay = task.get_next_retry_delay()
                
                trace_event("task_retrying", task_id=task.task_id, attempt=task.retry_count, delay=delay)
                
                # Re-queue with delay
                await asyncio.sleep(delay)
                self._queues[task.priority].put_nowait(task.task_id)
            else:
                task.state = TaskState.FAILED
                task.completed_at = datetime.utcnow()
                trace_event("task_failed", task_id=task.task_id, name=task.name, error=str(e))
        
        task.updated_at = datetime.utcnow()
        
        # Persist final state
        if self.config.enable_persistence and self.persistence_store:
            await self._persist_task(task)
        
        # Clean up running tasks
        self._running_tasks.pop(task.task_id, None)
    
    def _load_function(self, func_ref: str) -> Callable:
        """Load function from module:function reference."""
        module_name, func_name = func_ref.split(":", 1)
        module = __import__(module_name, fromlist=[func_name])
        
        # Handle nested attributes (e.g., Class.method)
        parts = func_name.split(".")
        func = module
        for part in parts:
            func = getattr(func, part)
        
        return func
    
    async def _checkpoint_task(self, task: TaskRecord, data: dict[str, Any]) -> None:
        """Save checkpoint for a task."""
        task.checkpoint_data.update(data)
        task.last_checkpoint = datetime.utcnow()
        task.updated_at = datetime.utcnow()
        
        if self.config.enable_persistence and self.persistence_store:
            await self._persist_task(task)
        
        trace_event("task_checkpoint", task_id=task.task_id, keys=list(data.keys()))
    
    async def _persist_task(self, task: TaskRecord) -> None:
        """Persist task to store."""
        if self.persistence_store:
            try:
                await self.persistence_store.save_task(task)
            except Exception as e:
                trace_event("task_persist_error", task_id=task.task_id, error=str(e))
    
    def get_task(self, task_id: str) -> Optional[TaskRecord]:
        """Get task by ID."""
        return self._tasks.get(task_id)
    
    def get_task_by_idempotency_key(self, key: str) -> Optional[TaskRecord]:
        """Get task by idempotency key."""
        task_id = self._idempotency_keys.get(key)
        if task_id:
            return self._tasks.get(task_id)
        return None
    
    def list_tasks(
        self,
        agent_id: Optional[str] = None,
        state: Optional[TaskState] = None,
        tags: Optional[list[str]] = None,
    ) -> list[TaskRecord]:
        """List tasks with filters."""
        tasks = list(self._tasks.values())
        
        if agent_id:
            tasks = [t for t in tasks if t.agent_id == agent_id]
        if state:
            tasks = [t for t in tasks if t.state == state]
        if tags:
            tasks = [t for t in tasks if any(tag in t.tags for tag in tags)]
        
        return sorted(tasks, key=lambda t: t.created_at, reverse=True)
    
    async def cancel_task(self, task_id: str) -> bool:
        """Cancel a task."""
        task = self._tasks.get(task_id)
        if not task:
            return False
        
        if task.is_terminal():
            return False
        
        # Cancel running task
        running_task = self._running_tasks.get(task_id)
        if running_task:
            running_task.cancel()
        
        task.state = TaskState.CANCELLED
        task.completed_at = datetime.utcnow()
        task.updated_at = datetime.utcnow()
        
        if self.config.enable_persistence and self.persistence_store:
            await self._persist_task(task)
        
        trace_event("task_cancelled", task_id=task_id)
        return True
    
    async def retry_task(self, task_id: str) -> bool:
        """Retry a failed task."""
        task = self._tasks.get(task_id)
        if not task:
            return False
        
        if task.state not in (TaskState.FAILED, TaskState.CANCELLED):
            return False
        
        # Reset for retry
        task.state = TaskState.QUEUED
        task.retry_count = 0
        task.error = None
        task.error_traceback = None
        task.result = None
        task.started_at = None
        task.completed_at = None
        task.updated_at = datetime.utcnow()
        
        self._queues[task.priority].put_nowait(task.task_id)
        
        if self.config.enable_persistence and self.persistence_store:
            await self._persist_task(task)
        
        trace_event("task_retry_manual", task_id=task_id)
        return True
    
    def get_stats(self) -> dict[str, Any]:
        """Get task manager statistics."""
        states = defaultdict(int)
        for task in self._tasks.values():
            states[task.state.value] += 1
        
        return {
            "total_tasks": len(self._tasks),
            "by_state": dict(states),
            "running_tasks": len(self._running_tasks),
            "queue_sizes": {
                p.name: q.qsize() for p, q in self._queues.items()
            },
            "workers": len(self._worker_tasks),
        }
    
    async def load_tasks(self, task_records: list[TaskRecord]) -> None:
        """Load tasks from persistence."""
        for task in task_records:
            self._tasks[task.task_id] = task
            if task.idempotency_key:
                self._idempotency_keys[task.idempotency_key] = task.task_id
            
            # Re-queue non-terminal tasks
            if not task.is_terminal():
                task.state = TaskState.QUEUED
                self._queues[task.priority].put_nowait(task.task_id)


async def create_task_manager(
    config: Optional[WorkerConfig] = None,
    persistence_store=None,
) -> TaskManager:
    """Factory to create task manager."""
    manager = TaskManager(config, persistence_store)
    await manager.start()
    return manager


# Global task manager
_task_manager: Optional[TaskManager] = None


def get_task_manager() -> TaskManager:
    """Get the global task manager."""
    global _task_manager
    if _task_manager is None:
        _task_manager = TaskManager()
    return _task_manager