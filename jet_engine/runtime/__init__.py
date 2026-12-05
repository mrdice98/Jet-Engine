"""JET ENGINE Runtime - Autonomous Agent Loop and Execution Engine.

This module provides the core runtime for autonomous agent execution,
including planning, execution, budgeting, and tracing.
"""

from .loop import (
    AutonomousAgentLoop,
    LoopPhase,
    AutonomousLoopConfig,
    TurnResult,
    AutonomousLoopResult,
    create_autonomous_loop,
)
from .planner import TaskPlanner, Plan, PlanStep, StepStatus
from .executor import PlanExecutor, ExecutionContext
from .budgets import BudgetManager, BudgetConfig, BudgetExceeded
from .cancellation import CancellationToken, CancellationError
from .traces import ExecutionTrace, TraceEvent, TraceEventType

__all__ = [
    "AutonomousAgentLoop",
    "LoopPhase",
    "AutonomousLoopConfig",
    "TurnResult",
    "AutonomousLoopResult",
    "create_autonomous_loop",
    "TaskPlanner",
    "Plan",
    "PlanStep",
    "StepStatus",
    "PlanExecutor",
    "ExecutionContext",
    "BudgetManager",
    "BudgetConfig",
    "BudgetExceeded",
    "CancellationToken",
    "CancellationError",
    "ExecutionTrace",
    "TraceEvent",
    "TraceEventType",
]