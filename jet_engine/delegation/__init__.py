"""JET ENGINE agent delegation.

Enables multi-agent workflows and task delegation.
"""

from __future__ import annotations

import asyncio
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any, Optional

from ..agent import Agent, AgentResponse
from ..telemetry import trace_event


class DelegationStatus(Enum):
    """Status of a delegation."""

    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


@dataclass
class DelegationTask:
    """A task delegated to another agent."""

    task_id: str
    source_agent_id: str
    target_agent_id: str
    instruction: str
    context: dict[str, Any] = field(default_factory=dict)
    status: DelegationStatus = DelegationStatus.PENDING
    result: Optional[AgentResponse] = None
    error: Optional[str] = None
    created_at: datetime = field(default_factory=datetime.utcnow)
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None


class DelegationManager:
    """Manages agent delegation."""

    def __init__(self):
        self._tasks: dict[str, DelegationTask] = {}
        self._agents: dict[str, Agent] = {}

    def register_agent(self, agent: Agent) -> None:
        """Register an agent for delegation."""
        self._agents[agent.config.agent_id] = agent

    def get_agent(self, agent_id: str) -> Optional[Agent]:
        """Get a registered agent."""
        return self._agents.get(agent_id)

    async def delegate(
        self,
        source_agent_id: str,
        target_agent_id: str,
        instruction: str,
        context: Optional[dict[str, Any]] = None,
    ) -> DelegationTask:
        """Delegate a task to another agent."""
        source_agent = self._agents.get(source_agent_id)
        target_agent = self._agents.get(target_agent_id)

        if not source_agent:
            raise ValueError(f"Source agent '{source_agent_id}' not found")
        if not target_agent:
            raise ValueError(f"Target agent '{target_agent_id}' not found")

        task = DelegationTask(
            task_id=str(uuid.uuid4()),
            source_agent_id=source_agent_id,
            target_agent_id=target_agent_id,
            instruction=instruction,
            context=context or {},
        )

        self._tasks[task.task_id] = task

        # Execute delegation
        asyncio.create_task(self._execute_delegation(task))

        return task

    async def _execute_delegation(self, task: DelegationTask) -> None:
        """Execute a delegation task."""
        task.status = DelegationStatus.RUNNING
        task.started_at = datetime.utcnow()

        trace_event(
            "delegation.start",
            task_id=task.task_id,
            source=task.source_agent_id,
            target=task.target_agent_id,
        )

        try:
            target_agent = self._agents[task.target_agent_id]
            
            # Prepare message with context
            message = task.instruction
            if task.context:
                import json
                context_str = json.dumps(task.context, default=str)
                message = f"{task.instruction}\n\nContext: {context_str}"

            result = await target_agent.run(message)
            task.result = result
            task.status = DelegationStatus.COMPLETED

            trace_event(
                "delegation.complete",
                task_id=task.task_id,
                target=task.target_agent_id,
            )

        except Exception as e:
            task.status = DelegationStatus.FAILED
            task.error = str(e)
            trace_event(
                "delegation.failed",
                task_id=task.task_id,
                target=task.target_agent_id,
                error=str(e),
            )

        finally:
            task.completed_at = datetime.utcnow()

    def get_task(self, task_id: str) -> Optional[DelegationTask]:
        """Get a delegation task."""
        return self._tasks.get(task_id)

    def list_tasks(
        self,
        source_agent_id: Optional[str] = None,
        target_agent_id: Optional[str] = None,
        status: Optional[DelegationStatus] = None,
    ) -> list[DelegationTask]:
        """List delegation tasks."""
        tasks = list(self._tasks.values())
        if source_agent_id:
            tasks = [t for t in tasks if t.source_agent_id == source_agent_id]
        if target_agent_id:
            tasks = [t for t in tasks if t.target_agent_id == target_agent_id]
        if status:
            tasks = [t for t in tasks if t.status == status]
        return sorted(tasks, key=lambda t: t.created_at, reverse=True)

    async def wait_for_task(self, task_id: str, timeout: Optional[float] = None) -> DelegationTask:
        """Wait for a delegation task to complete."""
        task = self._tasks.get(task_id)
        if not task:
            raise ValueError(f"Task '{task_id}' not found")

        start = datetime.utcnow()
        while task.status in (DelegationStatus.PENDING, DelegationStatus.RUNNING):
            if timeout and (datetime.utcnow() - start).total_seconds() > timeout:
                raise TimeoutError(f"Task '{task_id}' timed out")
            await asyncio.sleep(0.1)

        return task


class Workflow:
    """Multi-agent workflow definition."""

    def __init__(self, name: str, description: str = ""):
        self.name = name
        self.description = description
        self._steps: list[WorkflowStep] = []

    def add_step(
        self,
        agent_id: str,
        instruction: str,
        depends_on: Optional[list[str]] = None,
        name: Optional[str] = None,
    ) -> "Workflow":
        """Add a workflow step."""
        step = WorkflowStep(
            name=name or f"step_{len(self._steps) + 1}",
            agent_id=agent_id,
            instruction=instruction,
            depends_on=depends_on or [],
        )
        self._steps.append(step)
        return self

    def get_steps(self) -> list["WorkflowStep"]:
        """Get workflow steps."""
        return self._steps


@dataclass
class WorkflowStep:
    """A step in a workflow."""

    name: str
    agent_id: str
    instruction: str
    depends_on: list[str] = field(default_factory=list)


class WorkflowExecutor:
    """Executes multi-agent workflows."""

    def __init__(self, delegation_manager: DelegationManager):
        self.delegation_manager = delegation_manager

    async def execute(
        self,
        workflow: Workflow,
        source_agent_id: str,
        initial_context: Optional[dict[str, Any]] = None,
    ) -> dict[str, Any]:
        """Execute a workflow."""
        results = {}
        completed_steps = set()
        context = initial_context or {}

        trace_event("workflow.start", workflow=workflow.name)

        while len(completed_steps) < len(workflow._steps):
            # Find ready steps
            ready_steps = [
                step for step in workflow._steps
                if step.name not in completed_steps
                and all(dep in completed_steps for dep in step.depends_on)
            ]

            if not ready_steps:
                raise RuntimeError("Workflow deadlock: no ready steps")

            # Execute ready steps in parallel
            tasks = []
            for step in ready_steps:
                # Prepare instruction with previous results
                step_context = {**context}
                for dep_name in step.depends_on:
                    if dep_name in results:
                        step_context[dep_name] = results[dep_name]

                task = self.delegation_manager.delegate(
                    source_agent_id=source_agent_id,
                    target_agent_id=step.agent_id,
                    instruction=step.instruction,
                    context=step_context,
                )
                tasks.append((step.name, task))

            # Wait for all tasks
            for step_name, task in tasks:
                completed_task = await self.delegation_manager.wait_for_task(task.task_id)
                if completed_task.status == DelegationStatus.COMPLETED:
                    results[step_name] = completed_task.result.content if completed_task.result else ""
                    completed_steps.add(step_name)
                else:
                    raise RuntimeError(
                        f"Workflow step '{step_name}' failed: {completed_task.error}"
                    )

        trace_event("workflow.complete", workflow=workflow.name)
        return results


__all__ = [
    "DelegationStatus",
    "DelegationTask",
    "DelegationManager",
    "Workflow",
    "WorkflowStep",
    "WorkflowExecutor",
]