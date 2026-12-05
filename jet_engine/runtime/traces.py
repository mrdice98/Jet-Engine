"""Execution Traces - Detailed execution history for debugging and audit."""

from __future__ import annotations

import json
import uuid
from dataclasses import dataclass, field, asdict
from datetime import datetime
from enum import Enum
from typing import Any, Optional


class TraceEventType(Enum):
    """Types of trace events."""
    TASK_STARTED = "task_started"
    TASK_ENDED = "task_ended"
    TASK_COMPLETED = "task_completed"
    PLAN_CREATED = "plan_created"
    REPLAN_COMPLETED = "replan_completed"
    ITERATION_STARTED = "iteration_started"
    STEP_STARTED = "step_started"
    STEP_COMPLETED = "step_completed"
    TURN_COMPLETED = "turn_completed"
    TOOL_CALLED = "tool_called"
    TOOL_COMPLETED = "tool_completed"
    ERROR = "error"
    ERROR_RECOVERY_STARTED = "error_recovery_started"
    ERROR_RECOVERY_FAILED = "error_recovery_failed"
    MAX_ITERATIONS_REACHED = "max_iterations_reached"
    BUDGET_EXCEEDED = "budget_exceeded"
    CANCELLED = "cancelled"


@dataclass
class TraceEvent:
    """A single event in the execution trace."""
    
    event_id: str
    event_type: TraceEventType
    timestamp: datetime
    data: dict[str, Any] = field(default_factory=dict)
    parent_event_id: Optional[str] = None
    duration_ms: Optional[float] = None
    
    def to_dict(self) -> dict[str, Any]:
        return {
            "event_id": self.event_id,
            "event_type": self.event_type.value,
            "timestamp": self.timestamp.isoformat(),
            "data": self.data,
            "parent_event_id": self.parent_event_id,
            "duration_ms": self.duration_ms,
        }
    
    @classmethod
    def create(
        cls,
        event_type: TraceEventType,
        data: dict[str, Any],
        parent_event_id: Optional[str] = None,
    ) -> TraceEvent:
        return cls(
            event_id=str(uuid.uuid4()),
            event_type=event_type,
            timestamp=datetime.now(),
            data=data,
            parent_event_id=parent_event_id,
        )


@dataclass
class ExecutionTrace:
    """Complete execution trace for an autonomous agent run."""
    
    trace_id: str
    agent_id: str
    session_id: str
    task: str
    start_time: datetime
    end_time: Optional[datetime] = None
    events: list[TraceEvent] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)
    _event_index: dict[str, int] = field(default_factory=dict, init=False)
    
    def __post_init__(self):
        self._rebuild_index()
    
    def _rebuild_index(self) -> None:
        self._event_index = {e.event_id: i for i, e in enumerate(self.events)}
    
    def add_event(self, event: TraceEvent) -> None:
        """Add an event to the trace."""
        self.events.append(event)
        self._event_index[event.event_id] = len(self.events) - 1
    
    def get_event(self, event_id: str) -> Optional[TraceEvent]:
        """Get an event by ID."""
        idx = self._event_index.get(event_id)
        if idx is not None:
            return self.events[idx]
        return None
    
    def get_events_by_type(self, event_type: TraceEventType) -> list[TraceEvent]:
        """Get all events of a specific type."""
        return [e for e in self.events if e.event_type == event_type]
    
    def get_child_events(self, parent_event_id: str) -> list[TraceEvent]:
        """Get all child events of a parent event."""
        return [e for e in self.events if e.parent_event_id == parent_event_id]
    
    def get_duration_ms(self) -> Optional[float]:
        """Get total trace duration in milliseconds."""
        if self.end_time:
            return (self.end_time - self.start_time).total_seconds() * 1000
        return None
    
    def to_dict(self) -> dict[str, Any]:
        """Convert trace to dictionary."""
        return {
            "trace_id": self.trace_id,
            "agent_id": self.agent_id,
            "session_id": self.session_id,
            "task": self.task,
            "start_time": self.start_time.isoformat(),
            "end_time": self.end_time.isoformat() if self.end_time else None,
            "duration_ms": self.get_duration_ms(),
            "events": [e.to_dict() for e in self.events],
            "metadata": self.metadata,
        }
    
    def to_json(self, indent: int = 2) -> str:
        """Convert trace to JSON string."""
        return json.dumps(self.to_dict(), indent=indent)
    
    def save_to_file(self, filepath: str) -> None:
        """Save trace to file."""
        with open(filepath, 'w') as f:
            f.write(self.to_json())
    
    @classmethod
    def load_from_file(cls, filepath: str) -> ExecutionTrace:
        """Load trace from file."""
        with open(filepath, 'r') as f:
            data = json.load(f)
        
        trace = cls(
            trace_id=data["trace_id"],
            agent_id=data["agent_id"],
            session_id=data["session_id"],
            task=data["task"],
            start_time=datetime.fromisoformat(data["start_time"]),
            end_time=datetime.fromisoformat(data["end_time"]) if data["end_time"] else None,
            metadata=data.get("metadata", {}),
        )
        
        for event_data in data["events"]:
            event = TraceEvent(
                event_id=event_data["event_id"],
                event_type=TraceEventType(event_data["event_type"]),
                timestamp=datetime.fromisoformat(event_data["timestamp"]),
                data=event_data["data"],
                parent_event_id=event_data.get("parent_event_id"),
                duration_ms=event_data.get("duration_ms"),
            )
            trace.events.append(event)
        
        trace._rebuild_index()
        return trace
    
    def summarize(self) -> dict[str, Any]:
        """Get a summary of the trace."""
        event_counts = {}
        for event in self.events:
            event_counts[event.event_type.value] = event_counts.get(event.event_type.value, 0) + 1
        
        tool_events = self.get_events_by_type(TraceEventType.TOOL_CALLED)
        error_events = self.get_events_by_type(TraceEventType.ERROR)
        
        return {
            "trace_id": self.trace_id,
            "agent_id": self.agent_id,
            "session_id": self.session_id,
            "task": self.task,
            "duration_ms": self.get_duration_ms(),
            "total_events": len(self.events),
            "event_counts": event_counts,
            "tools_called": len(tool_events),
            "errors": len(error_events),
            "completed": self.end_time is not None,
        }


class TraceCollector:
    """Collects and manages traces for multiple runs."""
    
    def __init__(self, max_traces: int = 1000):
        self.max_traces = max_traces
        self.traces: list[ExecutionTrace] = []
    
    def add_trace(self, trace: ExecutionTrace) -> None:
        self.traces.append(trace)
        if len(self.traces) > self.max_traces:
            self.traces.pop(0)
    
    def get_trace(self, trace_id: str) -> Optional[ExecutionTrace]:
        for trace in self.traces:
            if trace.trace_id == trace_id:
                return trace
        return None
    
    def get_traces_for_agent(self, agent_id: str) -> list[ExecutionTrace]:
        return [t for t in self.traces if t.agent_id == agent_id]
    
    def get_traces_for_session(self, session_id: str) -> list[ExecutionTrace]:
        return [t for t in self.traces if t.session_id == session_id]
    
    def clear(self) -> None:
        self.traces.clear()
    
    def export_all(self, filepath: str) -> None:
        """Export all traces to a file."""
        data = [t.to_dict() for t in self.traces]
        with open(filepath, 'w') as f:
            json.dump(data, f, indent=2)