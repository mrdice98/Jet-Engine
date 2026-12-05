"""Task History - Audit trail and analytics for task execution."""

from __future__ import annotations

import asyncio
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any, Optional

from .record import TaskRecord, TaskState
from ..telemetry import trace_event


@dataclass
class TaskEvent:
    """A single event in task history."""
    event_id: str
    task_id: str
    event_type: str  # created, started, progress, checkpoint, completed, failed, cancelled, retried
    timestamp: datetime
    data: dict[str, Any] = field(default_factory=dict)
    metadata: dict[str, Any] = field(default_factory=dict)


class TaskHistory:
    """Manages task execution history and analytics."""
    
    def __init__(self, max_events: int = 100000):
        self.max_events = max_events
        self._events: list[TaskEvent] = []
        self._task_index: dict[str, list[int]] = defaultdict(list)  # task_id -> event indices
        self._lock = asyncio.Lock()
    
    async def record_event(
        self,
        task_id: str,
        event_type: str,
        data: dict[str, Any] = None,
        metadata: dict[str, Any] = None,
    ) -> TaskEvent:
        """Record a task event."""
        event = TaskEvent(
            event_id=f"evt_{len(self._events)}_{int(time.time() * 1000)}",
            task_id=task_id,
            event_type=event_type,
            timestamp=datetime.utcnow(),
            data=data or {},
            metadata=metadata or {},
        )
        
        async with self._lock:
            index = len(self._events)
            self._events.append(event)
            self._task_index[task_id].append(index)
            
            # Trim if over limit
            if len(self._events) > self.max_events:
                self._trim_events()
        
        return event
    
    def _trim_events(self) -> None:
        """Remove oldest events to stay within limit."""
        # Keep most recent events
        remove_count = len(self._events) - self.max_events
        self._events = self._events[remove_count:]
        
        # Rebuild index
        self._task_index.clear()
        for i, event in enumerate(self._events):
            self._task_index[event.task_id].append(i)
    
    async def get_task_history(self, task_id: str) -> list[TaskEvent]:
        """Get all events for a task."""
        async with self._lock:
            indices = self._task_index.get(task_id, [])
            return [self._events[i] for i in indices]
    
    async def get_events(
        self,
        event_type: Optional[str] = None,
        agent_id: Optional[str] = None,
        since: Optional[datetime] = None,
        until: Optional[datetime] = None,
        limit: int = 1000,
    ) -> list[TaskEvent]:
        """Get events with filters."""
        async with self._lock:
            events = self._events
            
            if event_type:
                events = [e for e in events if e.event_type == event_type]
            
            if since:
                events = [e for e in events if e.timestamp >= since]
            
            if until:
                events = [e for e in events if e.timestamp <= until]
            
            # Note: agent_id filtering would require task lookup
            # For now, skip that filter
            
            return events[-limit:]
    
    async def get_analytics(
        self,
        since: Optional[datetime] = None,
        until: Optional[datetime] = None,
    ) -> dict[str, Any]:
        """Get analytics from task history."""
        async with self._lock:
            events = self._events
            
            if since:
                events = [e for e in events if e.timestamp >= since]
            if until:
                events = [e for e in events if e.timestamp <= until]
            
            # Aggregate by event type
            by_type = defaultdict(int)
            by_hour = defaultdict(int)
            by_task = defaultdict(int)
            
            for event in events:
                by_type[event.event_type] += 1
                hour_key = event.timestamp.replace(minute=0, second=0, microsecond=0)
                by_hour[hour_key.isoformat()] += 1
                by_task[event.task_id] += 1
            
            # Task completion stats
            completed_tasks = set()
            failed_tasks = set()
            for event in events:
                if event.event_type == "completed":
                    completed_tasks.add(event.task_id)
                elif event.event_type == "failed":
                    failed_tasks.add(event.task_id)
            
            return {
                "total_events": len(events),
                "by_type": dict(by_type),
                "by_hour": dict(sorted(by_hour.items())),
                "unique_tasks": len(by_task),
                "completed_tasks": len(completed_tasks),
                "failed_tasks": len(failed_tasks),
                "success_rate": (
                    len(completed_tasks) / (len(completed_tasks) + len(failed_tasks))
                    if (completed_tasks or failed_tasks) else 0
                ),
                "period": {
                    "since": since.isoformat() if since else None,
                    "until": until.isoformat() if until else None,
                },
            }
    
    async def get_task_stats(self, task_id: str) -> dict[str, Any]:
        """Get statistics for a specific task."""
        events = await self.get_task_history(task_id)
        
        if not events:
            return {"task_id": task_id, "events": 0}
        
        created_event = next((e for e in events if e.event_type == "created"), None)
        started_event = next((e for e in events if e.event_type == "started"), None)
        completed_event = next((e for e in events if e.event_type == "completed"), None)
        failed_event = next((e for e in events if e.event_type == "failed"), None)
        cancelled_event = next((e for e in events if e.event_type == "cancelled"), None)
        
        duration = None
        if started_event and (completed_event or failed_event or cancelled_event):
            end_event = completed_event or failed_event or cancelled_event
            duration = (end_event.timestamp - started_event.timestamp).total_seconds()
        
        retries = sum(1 for e in events if e.event_type == "retried")
        checkpoints = sum(1 for e in events if e.event_type == "checkpoint")
        
        return {
            "task_id": task_id,
            "created_at": created_event.timestamp.isoformat() if created_event else None,
            "started_at": started_event.timestamp.isoformat() if started_event else None,
            "completed_at": completed_event.timestamp.isoformat() if completed_event else None,
            "failed_at": failed_event.timestamp.isoformat() if failed_event else None,
            "cancelled_at": cancelled_event.timestamp.isoformat() if cancelled_event else None,
            "duration_seconds": duration,
            "retries": retries,
            "checkpoints": checkpoints,
            "total_events": len(events),
            "final_state": (
                "completed" if completed_event else
                "failed" if failed_event else
                "cancelled" if cancelled_event else
                "running"
            ),
        }
    
    async def export(self, filepath: str) -> int:
        """Export history to JSON file."""
        import json
        
        async with self._lock:
            data = [
                {
                    "event_id": e.event_id,
                    "task_id": e.task_id,
                    "event_type": e.event_type,
                    "timestamp": e.timestamp.isoformat(),
                    "data": e.data,
                    "metadata": e.metadata,
                }
                for e in self._events
            ]
            
            with open(filepath, 'w') as f:
                json.dump(data, f, indent=2)
            
            return len(data)
    
    async def import_events(self, filepath: str) -> int:
        """Import events from JSON file."""
        import json
        
        with open(filepath, 'r') as f:
            data = json.load(f)
        
        count = 0
        async with self._lock:
            for item in data:
                event = TaskEvent(
                    event_id=item["event_id"],
                    task_id=item["task_id"],
                    event_type=item["event_type"],
                    timestamp=datetime.fromisoformat(item["timestamp"]),
                    data=item.get("data", {}),
                    metadata=item.get("metadata", {}),
                )
                index = len(self._events)
                self._events.append(event)
                self._task_index[event.task_id].append(index)
                count += 1
        
        return count
    
    def get_stats(self) -> dict[str, Any]:
        """Get history statistics."""
        return {
            "total_events": len(self._events),
            "tracked_tasks": len(self._task_index),
            "max_events": self.max_events,
        }


import time

async def create_task_history(max_events: int = 100000) -> TaskHistory:
    """Factory to create task history."""
    return TaskHistory(max_events)