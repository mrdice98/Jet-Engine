"""Autonomous Agent Loop - Core execution engine for autonomous agents.

Extends ConversationLoop with task planning, iterative reasoning,
completion detection, error recovery, budgets, cancellation, and execution traces.
"""

from __future__ import annotations

import asyncio
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import TYPE_CHECKING, Any, AsyncIterator, Callable, Optional

if TYPE_CHECKING:
    from ..agent import Agent, AgentSession

from ..agent import ChatMessage
from ..config import AgentConfig
from ..exceptions import AgentRuntimeError, ToolExecutionError
from ..providers import BaseProvider, ChatCompletionRequest, ChatMessage as ProviderChatMessage
from ..tools import ToolExecutor, ToolRegistry
from ..telemetry import trace_event, trace_span
from .budgets import BudgetManager, BudgetConfig, BudgetExceeded
from .cancellation import CancellationToken, CancellationError
from .planner import TaskPlanner, Plan, PlanStep, StepStatus
from .executor import PlanExecutor, ExecutionContext
from .traces import ExecutionTrace, TraceEvent, TraceEventType


class LoopPhase(Enum):
    """Phases of the autonomous loop execution."""
    PLANNING = "planning"
    EXECUTION = "execution"
    OBSERVATION = "observation"
    REASONING = "reasoning"
    COMPLETION = "completion"
    ERROR_RECOVERY = "error_recovery"
    TERMINATED = "terminated"


@dataclass
class AutonomousLoopConfig:
    """Configuration for autonomous agent loop."""
    
    max_iterations: int = 20
    max_turns_per_iteration: int = 5
    max_tokens: Optional[int] = None
    max_cost_usd: Optional[float] = None
    max_duration_seconds: Optional[float] = None
    temperature: float = 0.7
    stop_on_tool_error: bool = False
    enable_tool_calling: bool = True
    tool_timeout: float = 30.0
    parallel_tools: bool = True
    require_approval_for_mutating_tools: bool = True
    paper_trading_mode: bool = True
    planning_enabled: bool = True
    replanning_on_failure: bool = True
    max_replans: int = 3
    completion_detection: bool = True
    trace_enabled: bool = True


@dataclass
class TurnResult:
    """Result of a single conversation turn."""
    
    turn_number: int
    phase: LoopPhase
    user_message: Optional[str] = None
    assistant_message: Optional[str] = None
    tool_calls: list[dict[str, Any]] = field(default_factory=list)
    tool_results: list[dict[str, Any]] = field(default_factory=list)
    plan_step: Optional[PlanStep] = None
    error: Optional[str] = None
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class AutonomousLoopResult:
    """Result of a full autonomous agent loop execution."""
    
    session: "AgentSession"
    trace: ExecutionTrace
    turns: list[TurnResult] = field(default_factory=list)
    plan: Optional[Plan] = None
    final_response: Optional[str] = None
    total_tokens: int = 0
    total_cost_usd: float = 0.0
    total_duration_ms: float = 0
    completed: bool = False
    completion_reason: Optional[str] = None
    error: Optional[str] = None


class AutonomousAgentLoop:
    """Autonomous agent loop with planning, execution, and iterative reasoning.
    
    Extends ConversationLoop with:
    - Task planning and decomposition
    - Iterative reasoning with explicit phases
    - Completion detection
    - Error recovery and replanning
    - Token, cost, iteration, and time budgets
    - Cooperative cancellation
    - Detailed execution traces
    """
    
    def __init__(
        self,
        agent: "Agent",
        config: Optional[AutonomousLoopConfig] = None,
        tool_registry: Optional[ToolRegistry] = None,
        tool_executor: Optional[ToolExecutor] = None,
        budget_manager: Optional[BudgetManager] = None,
        cancellation_token: Optional[CancellationToken] = None,
    ):
        self.agent = agent
        self.config = config or AutonomousLoopConfig()
        self.tool_registry = tool_registry or ToolRegistry()
        self.tool_executor = tool_executor or ToolExecutor(self.tool_registry)
        self.budget_manager = budget_manager or BudgetManager(BudgetConfig(
            max_tokens=self.config.max_tokens,
            max_cost_usd=self.config.max_cost_usd,
            max_duration_seconds=self.config.max_duration_seconds,
        ))
        self.cancellation_token = cancellation_token or CancellationToken()
        
        # Planning and execution
        self.planner = TaskPlanner(agent)
        self.executor = PlanExecutor(agent, self.tool_executor)
        
        # State
        self._turn_handlers: list[Callable] = []
        self._logger = agent._logger
        self._current_iteration = 0
        self._current_turn = 0
        self._replan_count = 0
        self._trace: Optional[ExecutionTrace] = None
        self._plan: Optional[Plan] = None
        self._phase = LoopPhase.PLANNING
        
    def add_turn_handler(self, handler: Callable) -> None:
        """Add a handler to be called at the end of each turn."""
        self._turn_handlers.append(handler)
    
    @property
    def current_phase(self) -> LoopPhase:
        return self._phase
    
    @property
    def trace(self) -> Optional[ExecutionTrace]:
        return self._trace
    
    @property
    def plan(self) -> Optional[Plan]:
        return self._plan
    
    async def run(
        self,
        task: str,
        *,
        max_iterations: Optional[int] = None,
        stream: bool = False,
    ) -> AutonomousLoopResult:
        """Run the autonomous agent loop with a task.
        
        Args:
            task: The task description for the agent to accomplish
            max_iterations: Override max iterations
            stream: Whether to stream responses
            
        Returns:
            AutonomousLoopResult with execution details
        """
        session = self.agent.get_session()
        turns = []
        total_tokens = 0
        total_cost = 0.0
        start_time = time.time()
        
        max_iterations = max_iterations or self.config.max_iterations
        
        # Initialize trace
        self._trace = ExecutionTrace(
            trace_id=str(uuid.uuid4()),
            agent_id=self.agent.config.agent_id,
            session_id=session.session_id,
            task=task,
            start_time=datetime.now(),
        )
        
        # Add task as user message
        session.messages.append(ChatMessage(role="user", content=task))
        
        self._trace.add_event(TraceEvent.create(
            event_type=TraceEventType.TASK_STARTED,
            data={"task": task, "max_iterations": max_iterations},
        ))
        
        try:
            # Phase 1: Planning
            if self.config.planning_enabled:
                self._phase = LoopPhase.PLANNING
                self._plan = await self._create_plan(task)
                self._trace.add_event(TraceEvent.create(
                    event_type=TraceEventType.PLAN_CREATED,
                    data={"plan": self._plan.to_dict()},
                ))
            
            # Main execution loop
            for iteration in range(1, max_iterations + 1):
                self._current_iteration = iteration
                self.cancellation_token.check()
                self.budget_manager.check()
                
                self._trace.add_event(TraceEvent.create(
                    event_type=TraceEventType.ITERATION_STARTED,
                    data={"iteration": iteration},
                ))
                
                # Execute iteration
                iteration_complete = await self._execute_iteration(iteration, turns, stream)
                
                if iteration_complete:
                    break
                
                # Check for completion
                if self.config.completion_detection and await self._check_completion():
                    self._phase = LoopPhase.COMPLETION
                    self._trace.add_event(TraceEvent.create(
                        event_type=TraceEventType.TASK_COMPLETED,
                        data={"iterations": iteration},
                    ))
                    break
                    
            else:
                # Max iterations reached
                self._trace.add_event(TraceEvent.create(
                    event_type=TraceEventType.MAX_ITERATIONS_REACHED,
                    data={"iterations": iteration},
                ))
            
            duration_ms = (time.time() - start_time) * 1000
            
            # Get final response
            final_response = None
            for turn in reversed(turns):
                if turn.assistant_message:
                    final_response = turn.assistant_message
                    break
            
            completed = self._phase == LoopPhase.COMPLETION
            completion_reason = self._get_completion_reason()
            
            self._trace.add_event(TraceEvent.create(
                event_type=TraceEventType.TASK_ENDED,
                data={
                    "completed": completed,
                    "completion_reason": completion_reason,
                    "total_turns": len(turns),
                    "total_tokens": total_tokens,
                },
            ))
            self._trace.end_time = datetime.now()
            
            return AutonomousLoopResult(
                session=session,
                trace=self._trace,
                turns=turns,
                plan=self._plan,
                final_response=final_response,
                total_tokens=total_tokens,
                total_cost_usd=total_cost,
                total_duration_ms=duration_ms,
                completed=completed,
                completion_reason=completion_reason,
            )
            
        except CancellationError as e:
            self._trace.add_event(TraceEvent.create(
                event_type=TraceEventType.CANCELLED,
                data={"reason": str(e)},
            ))
            self._trace.end_time = datetime.now()
            return AutonomousLoopResult(
                session=session,
                trace=self._trace,
                turns=turns,
                plan=self._plan,
                final_response=None,
                total_tokens=total_tokens,
                total_cost_usd=total_cost,
                total_duration_ms=(time.time() - start_time) * 1000,
                completed=False,
                completion_reason="cancelled",
                error=str(e),
            )
            
        except BudgetExceeded as e:
            self._trace.add_event(TraceEvent.create(
                event_type=TraceEventType.BUDGET_EXCEEDED,
                data={"budget_type": type(e).__name__, "error": str(e)},
            ))
            self._trace.end_time = datetime.now()
            return AutonomousLoopResult(
                session=session,
                trace=self._trace,
                turns=turns,
                plan=self._plan,
                final_response=None,
                total_tokens=total_tokens,
                total_cost_usd=total_cost,
                total_duration_ms=(time.time() - start_time) * 1000,
                completed=False,
                completion_reason="budget_exceeded",
                error=str(e),
            )
            
        except Exception as e:
            self._trace.add_event(TraceEvent.create(
                event_type=TraceEventType.ERROR,
                data={"error": str(e), "error_type": type(e).__name__},
            ))
            self._trace.end_time = datetime.now()
            return AutonomousLoopResult(
                session=session,
                trace=self._trace,
                turns=turns,
                plan=self._plan,
                final_response=None,
                total_tokens=total_tokens,
                total_cost_usd=total_cost,
                total_duration_ms=(time.time() - start_time) * 1000,
                completed=False,
                completion_reason="error",
                error=str(e),
            )
    
    async def run_stream(
        self,
        task: str,
        *,
        max_iterations: Optional[int] = None,
    ) -> AsyncIterator[str]:
        """Run the autonomous agent loop with streaming.
        
        Yields:
            Content chunks as they arrive
        """
        # For streaming, we run the loop but yield content as it comes
        result = await self.run(task, max_iterations=max_iterations, stream=True)
        
        # Yield the final response
        if result.final_response:
            yield result.final_response
    
    async def _create_plan(self, task: str) -> Plan:
        """Create an execution plan for the task."""
        with trace_span("create_plan"):
            plan = await self.planner.create_plan(task)
            self._logger.info(f"Created plan with {len(plan.steps)} steps")
            return plan
    
    async def _execute_iteration(
        self,
        iteration: int,
        turns: list[TurnResult],
        stream: bool = False,
    ) -> bool:
        """Execute a single iteration of the autonomous loop.
        
        Returns:
            True if iteration should end (completion or error), False to continue
        """
        self._phase = LoopPhase.EXECUTION
        
        # Get next step to execute
        if self._plan:
            next_step = self._plan.get_next_pending_step()
            if next_step is None:
                # All steps completed
                return True
            
            next_step.status = StepStatus.IN_PROGRESS
            self._trace.add_event(TraceEvent.create(
                event_type=TraceEventType.STEP_STARTED,
                data={"step": next_step.to_dict()},
            ))
        
        # Execute turns within this iteration
        for turn_num in range(1, self.config.max_turns_per_iteration + 1):
            self._current_turn = turn_num
            self.cancellation_token.check()
            self.budget_manager.check()
            
            turn_result = await self._execute_turn(iteration, turn_num, stream)
            turns.append(turn_result)
            
            # Record turn in trace
            self._trace.add_event(TraceEvent.create(
                event_type=TraceEventType.TURN_COMPLETED,
                data={
                    "iteration": iteration,
                    "turn": turn_num,
                    "phase": turn_result.phase.value,
                    "tool_calls": len(turn_result.tool_calls),
                    "has_error": turn_result.error is not None,
                },
            ))
            
            # Update budget
            if turn_result.metadata.get("usage"):
                usage = turn_result.metadata["usage"]
                total_tokens = usage.get("total_tokens", 0)
                self.budget_manager.record_tokens(total_tokens)
            
            # Check for termination conditions
            if turn_result.error and self.config.stop_on_tool_error:
                await self._handle_error(turn_result)
                return True
            
            if not turn_result.tool_calls and turn_result.assistant_message:
                # No tool calls, check if step is complete
                if self._plan and next_step:
                    # Evaluate if step is complete
                    step_complete = await self._evaluate_step_completion(next_step, turn_result)
                    if step_complete:
                        next_step.status = StepStatus.COMPLETED
                
                # If we got a response without tools, we might be done with this step
                break
        
        return False
    
    async def _execute_turn(
        self,
        iteration: int,
        turn_number: int,
        stream: bool = False,
    ) -> TurnResult:
        """Execute a single conversation turn."""
        turn_result = TurnResult(
            turn_number=turn_number,
            phase=self._phase,
        )
        
        try:
            # Build request with tools if enabled
            tools = None
            if self.config.enable_tool_calling:
                tools = self.tool_registry.get_tool_definitions()
            
            # Add planning context if in planning phase
            if self._phase == LoopPhase.PLANNING and self._plan:
                planning_context = self._build_planning_context()
                # Inject planning context into system message or as context
            
            # Get provider and make request
            provider = self.agent.provider
            request = ChatCompletionRequest(
                model=self.agent.config.default_model,
                messages=self.agent.get_history(),
                temperature=self.config.temperature,
                max_tokens=self.config.max_tokens,
                stream=stream,
                tools=tools,
            )
            
            with trace_span(f"provider_request_iter_{iteration}_turn_{turn_number}"):
                if stream:
                    async for chunk in provider.chat_completion_stream(request):
                        if chunk.choices:
                            delta = chunk.choices[0].get("delta", {})
                            if "content" in delta and delta["content"]:
                                if turn_result.assistant_message is None:
                                    turn_result.assistant_message = ""
                                turn_result.assistant_message += delta["content"]
                            if "tool_calls" in delta:
                                for tc in delta["tool_calls"]:
                                    turn_result.tool_calls.append(tc)
                else:
                    completion = await provider.chat_completion(request)
                    
                    if completion.choices:
                        choice = completion.choices[0]
                        if "message" in choice:
                            msg = choice["message"]
                            turn_result.assistant_message = msg.get("content", "") or ""
                            if "tool_calls" in msg:
                                turn_result.tool_calls = msg["tool_calls"]
                        elif "delta" in choice:
                            delta = choice["delta"]
                            turn_result.assistant_message = delta.get("content", "") or ""
                            if "tool_calls" in delta:
                                turn_result.tool_calls = delta["tool_calls"]
                    
                    turn_result.metadata["usage"] = completion.usage
                    turn_result.metadata["model"] = completion.model
            
            # Check for mutating tools requiring approval
            if self.config.require_approval_for_mutating_tools:
                for tool_call in turn_result.tool_calls:
                    tool_name = tool_call.get("function", {}).get("name", "")
                    if self._is_mutating_tool(tool_name):
                        # Request approval (in real implementation, this would be async)
                        approved = await self._request_tool_approval(tool_call)
                        if not approved:
                            turn_result.error = f"Tool {tool_name} not approved"
                            turn_result.tool_calls = []
                            break
            
            # Execute tool calls if any
            if turn_result.tool_calls:
                self._phase = LoopPhase.OBSERVATION
                tool_results = await self._execute_tools(turn_result.tool_calls)
                turn_result.tool_results = tool_results
                
                # Add tool results to session
                for result in tool_results:
                    self.agent.session.messages.append(ChatMessage(
                        role="tool",
                        content=result.get("content", ""),
                        tool_call_id=result.get("tool_call_id"),
                        name=result.get("name"),
                    ))
                
                self._phase = LoopPhase.REASONING
            
            # Add assistant message to session
            if turn_result.assistant_message:
                self.agent.session.messages.append(ChatMessage(
                    role="assistant",
                    content=turn_result.assistant_message,
                    tool_calls=turn_result.tool_calls if turn_result.tool_calls else None,
                ))
            
            # Record turn in plan step if applicable
            if self._plan:
                next_step = self._plan.get_next_pending_step()
                if next_step:
                    turn_result.plan_step = next_step
                    next_step.add_turn_result(turn_result)
            
        except Exception as e:
            turn_result.error = str(e)
            self._logger.error(f"Turn {turn_number} error: {e}")
            await self._handle_error(turn_result)
        
        return turn_result
    
    async def _execute_tools(self, tool_calls: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Execute tool calls."""
        if not tool_calls:
            return []
        
        if self.config.parallel_tools and len(tool_calls) > 1:
            return await self.tool_executor.execute_parallel(
                tool_calls,
                timeout=self.config.tool_timeout,
            )
        else:
            return await self.tool_executor.execute_sequential(
                tool_calls,
                timeout=self.config.tool_timeout,
            )
    
    def _build_planning_context(self) -> str:
        """Build planning context from current plan."""
        if not self._plan:
            return ""
        
        context = "Current Plan:\n"
        for i, step in enumerate(self._plan.steps):
            status = step.status.value
            context += f"  {i+1}. [{status}] {step.description}\n"
        return context
    
    def _is_mutating_tool(self, tool_name: str) -> bool:
        """Check if a tool is mutating (requires approval)."""
        mutating_tools = {
            "execute_trade",
            "place_order",
            "cancel_order",
            "transfer_funds",
            "write_file",
            "delete_file",
            "send_email",
            "post_tweet",
            "publish_article",
            "deploy_contract",
            "execute_sql",
        }
        return tool_name in mutating_tools
    
    async def _request_tool_approval(self, tool_call: dict[str, Any]) -> bool:
        """Request approval for a mutating tool call.
        
        In production, this would integrate with an approval system.
        For now, paper trading mode auto-approves with logging.
        """
        if self.config.paper_trading_mode:
            self._logger.info(f"Paper trading mode: auto-approving {tool_call}")
            return True
        
        # In real implementation, this would prompt user or check approval policy
        self._logger.warning(f"Mutating tool requires approval: {tool_call}")
        return False
    
    async def _evaluate_step_completion(self, step: PlanStep, turn_result: TurnResult) -> bool:
        """Evaluate if a plan step is complete based on turn result."""
        # Simple heuristic: if we got a response without tool calls, step might be done
        # In production, this would use LLM-based evaluation
        if turn_result.assistant_message and not turn_result.tool_calls:
            # Check if response indicates completion
            completion_keywords = ["completed", "done", "finished", "complete", "success"]
            response_lower = turn_result.assistant_message.lower()
            for keyword in completion_keywords:
                if keyword in response_lower:
                    return True
        return False
    
    async def _check_completion(self) -> bool:
        """Check if the overall task is complete."""
        if not self._plan:
            return False
        
        # Check if all steps are completed
        all_completed = all(
            step.status == StepStatus.COMPLETED 
            for step in self._plan.steps
        )
        
        if all_completed:
            return True
        
        # Could also use LLM to evaluate completion
        return False
    
    async def _handle_error(self, turn_result: TurnResult) -> None:
        """Handle error with potential recovery/replanning."""
        self._phase = LoopPhase.ERROR_RECOVERY
        
        self._trace.add_event(TraceEvent.create(
            event_type=TraceEventType.ERROR_RECOVERY_STARTED,
            data={"error": turn_result.error, "replan_count": self._replan_count},
        ))
        
        if self.config.replanning_on_failure and self._replan_count < self.config.max_replans:
            self._replan_count += 1
            self._logger.info(f"Attempting replan (attempt {self._replan_count})")
            
            # Create new plan based on current state
            new_plan = await self.planner.replan(
                original_plan=self._plan,
                error=turn_result.error,
                completed_steps=[s for s in self._plan.steps if s.status == StepStatus.COMPLETED],
            )
            
            self._plan = new_plan
            self._trace.add_event(TraceEvent.create(
                event_type=TraceEventType.REPLAN_COMPLETED,
                data={"new_plan": new_plan.to_dict(), "attempt": self._replan_count},
            ))
        else:
            self._phase = LoopPhase.TERMINATED
            self._trace.add_event(TraceEvent.create(
                event_type=TraceEventType.ERROR_RECOVERY_FAILED,
                data={"max_replans_reached": self._replan_count >= self.config.max_replans},
            ))
    
    def _get_completion_reason(self) -> str:
        """Get human-readable completion reason."""
        if self._phase == LoopPhase.COMPLETION:
            return "task_completed"
        elif self._phase == LoopPhase.TERMINATED:
            return "terminated"
        elif self._current_iteration >= self.config.max_iterations:
            return "max_iterations_reached"
        else:
            return "unknown"
    
    async def close(self) -> None:
        """Close the loop and its resources."""
        await self.tool_executor.close()
        self.cancellation_token.cancel()
    
    def cancel(self) -> None:
        """Request cancellation of the loop."""
        self.cancellation_token.cancel()


async def create_autonomous_loop(
    agent: "Agent",
    config: Optional[AutonomousLoopConfig] = None,
    tool_registry: Optional[ToolRegistry] = None,
    budget_manager: Optional[BudgetManager] = None,
    cancellation_token: Optional[CancellationToken] = None,
) -> AutonomousAgentLoop:
    """Factory function to create an autonomous agent loop."""
    return AutonomousAgentLoop(
        agent,
        config,
        tool_registry,
        budget_manager=budget_manager,
        cancellation_token=cancellation_token,
    )