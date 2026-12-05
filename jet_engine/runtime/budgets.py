"""Budget Manager - Enforces token, cost, time, and iteration budgets."""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from enum import Enum
from typing import Optional


class BudgetType(Enum):
    TOKENS = "tokens"
    COST = "cost"
    DURATION = "duration"
    ITERATIONS = "iterations"


class BudgetExceeded(Exception):
    """Raised when a budget is exceeded."""
    
    def __init__(self, budget_type: BudgetType, limit: float, used: float):
        self.budget_type = budget_type
        self.limit = limit
        self.used = used
        super().__init__(
            f"{budget_type.value} budget exceeded: {used}/{limit}"
        )


@dataclass
class BudgetConfig:
    """Configuration for budgets."""
    
    max_tokens: Optional[int] = None
    max_cost_usd: Optional[float] = None
    max_duration_seconds: Optional[float] = None
    max_iterations: Optional[int] = None
    
    # Cost per 1K tokens (approximate)
    cost_per_1k_input_tokens: float = 0.01
    cost_per_1k_output_tokens: float = 0.03


@dataclass
class BudgetState:
    """Current budget state."""
    
    tokens_used: int = 0
    cost_usd: float = 0.0
    duration_seconds: float = 0.0
    iterations: int = 0
    start_time: float = field(default_factory=time.time)
    
    def update_duration(self) -> None:
        self.duration_seconds = time.time() - self.start_time


class BudgetManager:
    """Manages and enforces execution budgets."""
    
    def __init__(self, config: BudgetConfig):
        self.config = config
        self.state = BudgetState()
        self._callbacks: dict[BudgetType, list[callable]] = {
            BudgetType.TOKENS: [],
            BudgetType.COST: [],
            BudgetType.DURATION: [],
            BudgetType.ITERATIONS: [],
        }
        self._warned: set[BudgetType] = set()
    
    def record_tokens(self, tokens: int, is_output: bool = False) -> None:
        """Record token usage and update cost."""
        self.state.tokens_used += tokens
        
        # Estimate cost
        if is_output:
            cost = (tokens / 1000) * self.config.cost_per_1k_output_tokens
        else:
            cost = (tokens / 1000) * self.config.cost_per_1k_input_tokens
        self.state.cost_usd += cost
        
        self._check_budget(BudgetType.TOKENS)
        self._check_budget(BudgetType.COST)
    
    def record_iteration(self) -> None:
        """Record an iteration."""
        self.state.iterations += 1
        self._check_budget(BudgetType.ITERATIONS)
    
    def update_duration(self) -> None:
        """Update duration from start time."""
        self.state.update_duration()
        self._check_budget(BudgetType.DURATION)
    
    def check(self) -> None:
        """Check all budgets, raise if exceeded."""
        self.update_duration()
        self._check_budget(BudgetType.TOKENS, raise_on_exceed=True)
        self._check_budget(BudgetType.COST, raise_on_exceed=True)
        self._check_budget(BudgetType.DURATION, raise_on_exceed=True)
        self._check_budget(BudgetType.ITERATIONS, raise_on_exceed=True)
    
    def _check_budget(self, budget_type: BudgetType, raise_on_exceed: bool = False) -> bool:
        """Check a specific budget."""
        limit = self._get_limit(budget_type)
        used = self._get_used(budget_type)
        
        if limit is None:
            return True
        
        # Warn at 80%
        if used >= limit * 0.8 and budget_type not in self._warned:
            self._warned.add(budget_type)
            for callback in self._callbacks[budget_type]:
                try:
                    callback(budget_type, used, limit, "warning")
                except Exception:
                    pass
        
        # Check exceed
        if used >= limit:
            for callback in self._callbacks[budget_type]:
                try:
                    callback(budget_type, used, limit, "exceeded")
                except Exception:
                    pass
            
            if raise_on_exceed:
                raise BudgetExceeded(budget_type, limit, used)
            return False
        
        return True
    
    def _get_limit(self, budget_type: BudgetType) -> Optional[float]:
        if budget_type == BudgetType.TOKENS:
            return float(self.config.max_tokens) if self.config.max_tokens else None
        elif budget_type == BudgetType.COST:
            return self.config.max_cost_usd
        elif budget_type == BudgetType.DURATION:
            return self.config.max_duration_seconds
        elif budget_type == BudgetType.ITERATIONS:
            return float(self.config.max_iterations) if self.config.max_iterations else None
        return None
    
    def _get_used(self, budget_type: BudgetType) -> float:
        if budget_type == BudgetType.TOKENS:
            return float(self.state.tokens_used)
        elif budget_type == BudgetType.COST:
            return self.state.cost_usd
        elif budget_type == BudgetType.DURATION:
            return self.state.duration_seconds
        elif budget_type == BudgetType.ITERATIONS:
            return float(self.state.iterations)
        return 0.0
    
    def on_budget_event(self, budget_type: BudgetType, callback: callable) -> None:
        """Register a callback for budget events."""
        self._callbacks[budget_type].append(callback)
    
    def get_remaining(self, budget_type: BudgetType) -> Optional[float]:
        """Get remaining budget."""
        limit = self._get_limit(budget_type)
        if limit is None:
            return None
        used = self._get_used(budget_type)
        return max(0, limit - used)
    
    def get_utilization(self, budget_type: BudgetType) -> Optional[float]:
        """Get budget utilization as fraction (0-1)."""
        limit = self._get_limit(budget_type)
        if limit is None or limit == 0:
            return None
        used = self._get_used(budget_type)
        return min(1.0, used / limit)
    
    def reset(self) -> None:
        """Reset budget state."""
        self.state = BudgetState()
        self._warned.clear()
    
    def to_dict(self) -> dict[str, Any]:
        """Get budget state as dictionary."""
        return {
            "tokens_used": self.state.tokens_used,
            "cost_usd": self.state.cost_usd,
            "duration_seconds": self.state.duration_seconds,
            "iterations": self.state.iterations,
            "limits": {
                "max_tokens": self.config.max_tokens,
                "max_cost_usd": self.config.max_cost_usd,
                "max_duration_seconds": self.config.max_duration_seconds,
                "max_iterations": self.config.max_iterations,
            },
            "remaining": {
                "tokens": self.get_remaining(BudgetType.TOKENS),
                "cost_usd": self.get_remaining(BudgetType.COST),
                "duration_seconds": self.get_remaining(BudgetType.DURATION),
                "iterations": self.get_remaining(BudgetType.ITERATIONS),
            },
            "utilization": {
                "tokens": self.get_utilization(BudgetType.TOKENS),
                "cost": self.get_utilization(BudgetType.COST),
                "duration": self.get_utilization(BudgetType.DURATION),
                "iterations": self.get_utilization(BudgetType.ITERATIONS),
            },
        }