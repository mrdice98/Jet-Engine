"""JET ENGINE scheduler.

Background task scheduling and cron-like functionality.
"""

from __future__ import annotations

import asyncio
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import Enum
from typing import Any, Callable, Optional

from ..telemetry import trace_event


class TaskStatus(Enum):
    """Task status."""

    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


@dataclass
class ScheduledTask:
    """A scheduled task."""

    task_id: str
    name: str
    func: Callable
    args: tuple = field(default_factory=tuple)
    kwargs: dict[str, Any] = field(default_factory=dict)
    cron: Optional[str] = None  # Cron expression
    interval: Optional[float] = None  # Seconds
    run_at: Optional[datetime] = None  # Specific time
    max_runs: Optional[int] = None
    run_count: int = 0
    status: TaskStatus = TaskStatus.PENDING
    next_run: Optional[datetime] = None
    last_run: Optional[datetime] = None
    last_result: Any = None
    last_error: Optional[str] = None
    created_at: datetime = field(default_factory=datetime.utcnow)


class Scheduler:
    """Task scheduler."""

    def __init__(self):
        self._tasks: dict[str, ScheduledTask] = {}
        self._running: bool = False
        self._scheduler_task: Optional[asyncio.Task] = None

    def add_task(
        self,
        name: str,
        func: Callable,
        *args,
        cron: Optional[str] = None,
        interval: Optional[float] = None,
        run_at: Optional[datetime] = None,
        max_runs: Optional[int] = None,
        **kwargs,
    ) -> str:
        """Add a scheduled task."""
        if not cron and not interval and not run_at:
            raise ValueError("Must specify cron, interval, or run_at")

        task_id = str(uuid.uuid4())
        task = ScheduledTask(
            task_id=task_id,
            name=name,
            func=func,
            args=args,
            kwargs=kwargs,
            cron=cron,
            interval=interval,
            run_at=run_at,
            max_runs=max_runs,
        )

        self._calculate_next_run(task)
        self._tasks[task_id] = task
        trace_event("scheduler.task_added", task_id=task_id, name=name)
        return task_id

    def _calculate_next_run(self, task: ScheduledTask) -> None:
        """Calculate next run time."""
        now = datetime.utcnow()

        if task.run_at and task.run_count == 0:
            task.next_run = task.run_at
        elif task.interval:
            if task.last_run:
                task.next_run = task.last_run + timedelta(seconds=task.interval)
            else:
                task.next_run = now + timedelta(seconds=task.interval)
        elif task.cron:
            task.next_run = self._next_cron_run(task.cron, now)

    def _next_cron_run(self, cron_expr: str, from_time: datetime) -> datetime:
        """Calculate next run from cron expression (simplified)."""
        # Simplified cron: only supports interval-like expressions
        # For full cron support, would need croniter library
        parts = cron_expr.split()
        if len(parts) == 5:
            minute, hour, day, month, dow = parts
            # Very basic - just run at the specified minute/hour
            if minute != "*" and hour != "*":
                next_run = from_time.replace(
                    minute=int(minute),
                    hour=int(hour),
                    second=0,
                    microsecond=0,
                )
                if next_run <= from_time:
                    next_run += timedelta(days=1)
                return next_run
        # Default to 1 hour
        return from_time + timedelta(hours=1)

    def remove_task(self, task_id: str) -> bool:
        """Remove a task."""
        if task_id in self._tasks:
            del self._tasks[task_id]
            return True
        return False

    def get_task(self, task_id: str) -> Optional[ScheduledTask]:
        """Get a task."""
        return self._tasks.get(task_id)

    def list_tasks(self, status: Optional[TaskStatus] = None) -> list[ScheduledTask]:
        """List tasks."""
        tasks = list(self._tasks.values())
        if status:
            tasks = [t for t in tasks if t.status == status]
        return sorted(tasks, key=lambda t: t.next_run or datetime.max)

    async def start(self) -> None:
        """Start the scheduler."""
        if self._running:
            return
        self._running = True
        self._scheduler_task = asyncio.create_task(self._run_loop())
        trace_event("scheduler.started")

    async def stop(self) -> None:
        """Stop the scheduler."""
        self._running = False
        if self._scheduler_task:
            self._scheduler_task.cancel()
            try:
                await self._scheduler_task
            except asyncio.CancelledError:
                pass
        trace_event("scheduler.stopped")

    async def _run_loop(self) -> None:
        """Main scheduler loop."""
        while self._running:
            try:
                await self._check_tasks()
            except Exception as e:
                trace_event("scheduler.loop_error", error=str(e))
            await asyncio.sleep(1)  # Check every second

    async def _check_tasks(self) -> None:
        """Check and run due tasks."""
        now = datetime.utcnow()
        for task in list(self._tasks.values()):
            if task.status in (TaskStatus.CANCELLED, TaskStatus.FAILED):
                continue
            if task.max_runs and task.run_count >= task.max_runs:
                task.status = TaskStatus.COMPLETED
                continue
            if task.next_run and task.next_run <= now:
                await self._run_task(task)

    async def _run_task(self, task: ScheduledTask) -> None:
        """Run a single task."""
        task.status = TaskStatus.RUNNING
        task.last_run = datetime.utcnow()
        trace_event("scheduler.task_start", task_id=task.task_id, name=task.name)

        try:
            if asyncio.iscoroutinefunction(task.func):
                result = await task.func(*task.args, **task.kwargs)
            else:
                result = await asyncio.to_thread(task.func, *task.args, **task.kwargs)

            task.last_result = result
            task.run_count += 1
            task.status = TaskStatus.PENDING if (task.interval or task.cron) else TaskStatus.COMPLETED
            task.last_error = None

            trace_event("scheduler.task_complete", task_id=task.task_id, name=task.name)

        except Exception as e:
            task.last_error = str(e)
            task.status = TaskStatus.FAILED
            trace_event("scheduler.task_failed", task_id=task.task_id, name=task.name, error=str(e))

        self._calculate_next_run(task)


# Global scheduler
_scheduler: Optional[Scheduler] = None


def get_scheduler() -> Scheduler:
    """Get the global scheduler."""
    global _scheduler
    if _scheduler is None:
        _scheduler = Scheduler()
    return _scheduler


async def schedule_task(
    name: str,
    func: Callable,
    *args,
    cron: Optional[str] = None,
    interval: Optional[float] = None,
    run_at: Optional[datetime] = None,
    max_runs: Optional[int] = None,
    **kwargs,
) -> str:
    """Schedule a task."""
    scheduler = get_scheduler()
    return scheduler.add_task(name, func, *args, cron=cron, interval=interval, run_at=run_at, max_runs=max_runs, **kwargs)


__all__ = [
    "TaskStatus",
    "ScheduledTask",
    "Scheduler",
    "get_scheduler",
    "schedule_task",
]