"""Task Planner - Decomposes tasks into executable plans."""

from __future__ import annotations

import json
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import TYPE_CHECKING, Any, Optional

if TYPE_CHECKING:
    from ..agent import Agent

from ..telemetry import trace_span


class StepStatus(Enum):
    """Status of a plan step."""
    PENDING = "pending"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    FAILED = "failed"
    SKIPPED = "skipped"


@dataclass
class PlanStep:
    """A single step in an execution plan."""
    
    step_id: str
    description: str
    expected_outcome: str
    required_tools: list[str] = field(default_factory=list)
    dependencies: list[str] = field(default_factory=list)  # step_ids
    status: StepStatus = StepStatus.PENDING
    assigned_agent: Optional[str] = None
    turn_results: list[Any] = field(default_factory=list)
    error: Optional[str] = None
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    metadata: dict[str, Any] = field(default_factory=dict)
    
    def to_dict(self) -> dict[str, Any]:
        return {
            "step_id": self.step_id,
            "description": self.description,
            "expected_outcome": self.expected_outcome,
            "required_tools": self.required_tools,
            "dependencies": self.dependencies,
            "status": self.status.value,
            "assigned_agent": self.assigned_agent,
            "error": self.error,
            "started_at": self.started_at.isoformat() if self.started_at else None,
            "completed_at": self.completed_at.isoformat() if self.completed_at else None,
            "metadata": self.metadata,
        }
    
    def add_turn_result(self, result: Any) -> None:
        self.turn_results.append(result)
    
    def can_start(self, completed_steps: set[str]) -> bool:
        """Check if all dependencies are completed."""
        return all(dep in completed_steps for dep in self.dependencies)


@dataclass
class Plan:
    """Execution plan composed of steps."""
    
    plan_id: str
    task: str
    steps: list[PlanStep] = field(default_factory=list)
    created_at: datetime = field(default_factory=datetime.now)
    updated_at: datetime = field(default_factory=datetime.now)
    metadata: dict[str, Any] = field(default_factory=dict)
    
    def add_step(self, step: PlanStep) -> None:
        self.steps.append(step)
        self.updated_at = datetime.now()
    
    def get_step(self, step_id: str) -> Optional[PlanStep]:
        for step in self.steps:
            if step.step_id == step_id:
                return step
        return None
    
    def get_next_pending_step(self) -> Optional[PlanStep]:
        """Get the next step that can be executed."""
        completed = {s.step_id for s in self.steps if s.status == StepStatus.COMPLETED}
        
        for step in self.steps:
            if step.status == StepStatus.PENDING and step.can_start(completed):
                return step
        return None
    
    def get_completed_steps(self) -> list[PlanStep]:
        return [s for s in self.steps if s.status == StepStatus.COMPLETED]
    
    def get_failed_steps(self) -> list[PlanStep]:
        return [s for s in self.steps if s.status == StepStatus.FAILED]
    
    def is_complete(self) -> bool:
        return all(s.status in (StepStatus.COMPLETED, StepStatus.SKIPPED) for s in self.steps)
    
    def to_dict(self) -> dict[str, Any]:
        return {
            "plan_id": self.plan_id,
            "task": self.task,
            "steps": [s.to_dict() for s in self.steps],
            "created_at": self.created_at.isoformat(),
            "updated_at": self.updated_at.isoformat(),
            "metadata": self.metadata,
            "complete": self.is_complete(),
        }


class TaskPlanner:
    """Plans tasks by decomposing them into executable steps."""
    
    def __init__(self, agent: "Agent"):
        self.agent = agent
        self._logger = agent._logger
    
    async def create_plan(self, task: str, context: Optional[dict[str, Any]] = None) -> Plan:
        """Create an execution plan for a task."""
        with trace_span("create_plan"):
            plan = Plan(
                plan_id=str(uuid.uuid4()),
                task=task,
            )
            
            # Use LLM to decompose task into steps
            steps = await self._decompose_task(task, context)
            
            for i, step_data in enumerate(steps):
                step = PlanStep(
                    step_id=str(uuid.uuid4()),
                    description=step_data.get("description", ""),
                    expected_outcome=step_data.get("expected_outcome", ""),
                    required_tools=step_data.get("required_tools", []),
                    dependencies=step_data.get("dependencies", []),
                    metadata=step_data.get("metadata", {}),
                )
                plan.add_step(step)
            
            self._logger.info(f"Created plan {plan.plan_id} with {len(plan.steps)} steps")
            return plan
    
    async def replan(
        self,
        original_plan: Plan,
        error: str,
        completed_steps: list[PlanStep],
    ) -> Plan:
        """Create a new plan after a failure."""
        with trace_span("replan"):
            # Get context from completed steps
            completed_context = self._summarize_completed(completed_steps)
            
            # Create new task description incorporating error and progress
            remaining_task = f"""
Original task: {original_plan.task}

Error encountered: {error}

Progress so far: {completed_context}

Create a new plan to complete the remaining work, avoiding the error.
"""
            
            new_plan = await self.create_plan(remaining_task.strip())
            new_plan.metadata["replan_of"] = original_plan.plan_id
            new_plan.metadata["error"] = error
            return new_plan
    
    async def _decompose_task(
        self,
        task: str,
        context: Optional[dict[str, Any]] = None,
    ) -> list[dict[str, Any]]:
        """Decompose task into steps using LLM."""
        # Build planning prompt
        tools_available = self._get_available_tools()
        
        prompt = f"""You are a task planner. Decompose the following task into executable steps.

Task: {task}

Available tools: {json.dumps(tools_available, indent=2)}

Context: {json.dumps(context or {}, indent=2)}

Return a JSON array of steps, each with:
- description: What this step does
- expected_outcome: What should be true after this step
- required_tools: List of tool names needed
- dependencies: List of step indices this depends on (0-based)
- metadata: Any additional info

Example:
[
  {{
    "description": "Research current market conditions",
    "expected_outcome": "Have current price data and trends",
    "required_tools": ["web_search", "get_market_data"],
    "dependencies": [],
    "metadata": {{}}
  }},
  {{
    "description": "Analyze technical indicators",
    "expected_outcome": "Identify support/resistance levels",
    "required_tools": ["calculate_indicators"],
    "dependencies": [0],
    "metadata": {{}}
  }}
]

Return ONLY the JSON array, no additional text."""
        
        # Use agent's provider to generate plan
        try:
            from ..providers import ChatCompletionRequest, ChatMessage
            
            request = ChatCompletionRequest(
                model=self.agent.config.default_model,
                messages=[
                    ChatMessage(role="system", content="You are a precise task planner. Output only valid JSON."),
                    ChatMessage(role="user", content=prompt),
                ],
                temperature=0.3,
                max_tokens=2000,
            )
            
            completion = await self.agent.provider.chat_completion(request)
            
            if completion.choices:
                content = completion.choices[0].get("message", {}).get("content", "[]")
                steps = json.loads(content)
                return steps if isinstance(steps, list) else []
            
        except Exception as e:
            self._logger.warning(f"LLM planning failed, using fallback: {e}")
        
        # Fallback: simple single-step plan
        return [{
            "description": task,
            "expected_outcome": "Task completed",
            "required_tools": [],
            "dependencies": [],
            "metadata": {"fallback": True},
        }]
    
    def _get_available_tools(self) -> list[dict[str, Any]]:
        """Get list of available tools for planning."""
        if hasattr(self.agent, 'tool_registry') and self.agent.tool_registry:
            return self.agent.tool_registry.get_tool_definitions()
        return []
    
    def _summarize_completed(self, completed_steps: list[PlanStep]) -> str:
        """Summarize completed steps for replanning context."""
        if not completed_steps:
            return "No steps completed yet."
        
        summary = []
        for step in completed_steps:
            summary.append(f"- {step.description}: {step.expected_outcome}")
        return "\n".join(summary)