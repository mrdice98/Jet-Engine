"""Delegation - Enhanced agent delegation and workflow management."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any, Optional


class DelegationStatus(Enum):
    """Status of a delegation task."""
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


@dataclass
class DelegationTask:
    """A task delegated to another agent."""
    task_id: str
    from_agent: str
    to_agent: str
    action: str
    payload: dict[str, Any]
    status: DelegationStatus = DelegationStatus.PENDING
    result: Optional[Any] = None
    error: Optional[str] = None
    created_at: datetime = field(default_factory=datetime.utcnow)
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class WorkflowStep:
    """A step in a workflow."""
    step_id: str
    name: str
    agent_id: str
    action: str
    payload: dict[str, Any]
    dependencies: list[str] = field(default_factory=list)  # Step IDs that must complete first
    condition: Optional[str] = None  # Optional condition for execution
    timeout_seconds: int = 300


@dataclass
class Workflow:
    """A multi-agent workflow definition."""
    workflow_id: str
    name: str
    description: str
    steps: list[WorkflowStep]
    created_at: datetime = field(default_factory=datetime.utcnow)
    metadata: dict[str, Any] = field(default_factory=dict)


class DelegationManager:
    """Manages delegation tasks and workflows."""
    
    def __init__(self, agent_registry, communicator):
        self.agent_registry = agent_registry
        self.communicator = communicator
        self._tasks: dict[str, DelegationTask] = {}
        self._workflows: dict[str, Workflow] = {}
    
    async def delegate(
        self,
        from_agent: str,
        to_agent: str,
        action: str,
        payload: dict[str, Any],
        metadata: Optional[dict[str, Any]] = None,
    ) -> DelegationTask:
        """Delegate a task to another agent."""
        import uuid
        task = DelegationTask(
            task_id=str(uuid.uuid4()),
            from_agent=from_agent,
            to_agent=to_agent,
            action=action,
            payload=payload,
            metadata=metadata or {},
        )
        self._tasks[task.task_id] = task
        return task
    
    def get_task(self, task_id: str) -> Optional[DelegationTask]:
        """Get a delegation task by ID."""
        return self._tasks.get(task_id)
    
    def list_tasks(
        self,
        from_agent: Optional[str] = None,
        to_agent: Optional[str] = None,
        status: Optional[DelegationStatus] = None,
    ) -> list[DelegationTask]:
        """List delegation tasks with optional filters."""
        tasks = list(self._tasks.values())
        if from_agent:
            tasks = [t for t in tasks if t.from_agent == from_agent]
        if to_agent:
            tasks = [t for t in tasks if t.to_agent == to_agent]
        if status:
            tasks = [t for t in tasks if t.status == status]
        return tasks


class WorkflowExecutor:
    """Executes multi-agent workflows."""
    
    def __init__(self, delegation_manager: DelegationManager):
        self.delegation_manager = delegation_manager
        self._running_workflows: dict[str, dict] = {}
    
    async def execute_workflow(self, workflow: Workflow, initial_payload: dict[str, Any]) -> dict[str, Any]:
        """Execute a workflow."""
        # This is a placeholder implementation
        results = {}
        for step in workflow.steps:
            task = await self.delegation_manager.delegate(
                from_agent="workflow",
                to_agent=step.agent_id,
                action=step.action,
                payload={**initial_payload, **step.payload},
            )
            results[step.step_id] = task
        return results
    
    def get_workflow_status(self, workflow_id: str) -> Optional[dict]:
        """Get the status of a running workflow."""
        return self._running_workflows.get(workflow_id)