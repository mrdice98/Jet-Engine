"""Loop Prevention - Prevents infinite delegation loops."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any, Optional

from ..telemetry import trace_event


@dataclass
class DelegationEdge:
    """A delegation relationship."""
    source: str
    target: str
    task_type: str
    created_at: datetime = field(default_factory=datetime.utcnow)
    depth: int = 1


class LoopPrevention:
    """Prevents infinite delegation loops and enforces limits."""
    
    def __init__(
        self,
        max_depth: int = 5,
        max_delegations_per_task: int = 10,
        max_delegations_per_minute: int = 20,
        cooldown_seconds: int = 60,
    ):
        self.max_depth = max_depth
        self.max_delegations_per_task = max_delegations_per_task
        self.max_delegations_per_minute = max_delegations_per_minute
        self.cooldown_seconds = cooldown_seconds
        
        # Delegation graph
        self._edges: list[DelegationEdge] = []
        self._active_chains: dict[str, list[str]] = {}  # task_id -> chain of agents
        
        # Rate limiting
        self._delegation_times: dict[str, list[datetime]] = defaultdict(list)
        
        # Cooldown tracking
        self._cooldowns: dict[str, datetime] = {}
    
    def check_delegation(
        self,
        source: str,
        target: str,
        task_id: str,
        task_type: str = "default",
    ) -> tuple[bool, Optional[str]]:
        """
        Check if delegation is allowed.
        
        Returns:
            (allowed, reason_if_denied)
        """
        # Check cooldown
        if target in self._cooldowns:
            if datetime.utcnow() < self._cooldowns[target]:
                return False, f"Target agent {target} in cooldown"
        
        # Check rate limit
        if not self._check_rate_limit(source):
            return False, f"Source agent {source} exceeded rate limit"
        
        # Check depth
        chain = self._active_chains.get(task_id, [])
        if len(chain) >= self.max_depth:
            return False, f"Max delegation depth ({self.max_depth}) reached"
        
        # Check for cycles
        if target in chain:
            return False, f"Delegation would create cycle: {' -> '.join(chain + [target])}"
        
        # Check per-task limit
        task_delegations = sum(1 for e in self._edges if e.task_type == task_type)
        if task_delegations >= self.max_delegations_per_task:
            return False, f"Max delegations per task ({self.max_delegations_per_task}) reached"
        
        return True, None
    
    def _check_rate_limit(self, agent: str) -> bool:
        """Check if agent is within rate limits."""
        now = datetime.utcnow()
        cutoff = now - timedelta(minutes=1)
        
        # Clean old entries
        times = self._delegation_times[agent]
        while times and times[0] < cutoff:
            times.pop(0)
        
        if len(times) >= self.max_delegations_per_minute:
            return False
        
        return True
    
    def record_delegation(
        self,
        source: str,
        target: str,
        task_id: str,
        task_type: str = "default",
    ) -> None:
        """Record a delegation for tracking."""
        chain = self._active_chains.get(task_id, [])
        depth = len(chain) + 1
        
        edge = DelegationEdge(
            source=source,
            target=target,
            task_type=task_type,
            depth=depth,
        )
        self._edges.append(edge)
        
        # Update chain
        chain.append(target)
        self._active_chains[task_id] = chain
        
        # Update rate limit
        self._delegation_times[source].append(datetime.utcnow())
        
        trace_event("delegation_recorded",
                   source=source,
                   target=target,
                   task_id=task_id,
                   depth=depth)
    
    def complete_task(self, task_id: str) -> None:
        """Mark task as complete, clean up chain."""
        chain = self._active_chains.pop(task_id, None)
        if chain:
            trace_event("delegation_chain_completed", task_id=task_id, length=len(chain))
    
    def set_cooldown(self, agent: str, duration_seconds: Optional[int] = None) -> None:
        """Set cooldown for an agent."""
        duration = duration_seconds or self.cooldown_seconds
        self._cooldowns[agent] = datetime.utcnow() + timedelta(seconds=duration)
        trace_event("delegation_cooldown_set", agent=agent, duration=duration)
    
    def clear_cooldown(self, agent: str) -> None:
        """Clear cooldown for an agent."""
        self._cooldowns.pop(agent, None)
    
    def get_chain(self, task_id: str) -> list[str]:
        """Get current delegation chain for a task."""
        return self._active_chains.get(task_id, []).copy()
    
    def get_depth(self, task_id: str) -> int:
        """Get current delegation depth for a task."""
        return len(self._active_chains.get(task_id, []))
    
    def get_stats(self) -> dict[str, Any]:
        """Get loop prevention statistics."""
        return {
            "max_depth": self.max_depth,
            "max_delegations_per_task": self.max_delegations_per_task,
            "max_delegations_per_minute": self.max_delegations_per_minute,
            "active_chains": len(self._active_chains),
            "total_edges": len(self._edges),
            "agents_in_cooldown": len(self._cooldowns),
            "rate_limited_agents": sum(
                1 for times in self._delegation_times.values()
                if len(times) >= self.max_delegations_per_minute
            ),
        }
    
    def get_delegation_graph(self) -> dict[str, list[str]]:
        """Get delegation graph as adjacency list."""
        graph = defaultdict(set)
        for edge in self._edges:
            graph[edge.source].add(edge.target)
        return {k: list(v) for k, v in graph.items()}
    
    def detect_potential_loops(self) -> list[list[str]]:
        """Detect potential loops in the delegation graph."""
        graph = self.get_delegation_graph()
        loops = []
        
        def dfs(node, path, visited):
            if node in path:
                # Found a cycle
                idx = path.index(node)
                cycle = path[idx:] + [node]
                if cycle not in loops:
                    loops.append(cycle)
                return
            
            if node in visited:
                return
            
            visited.add(node)
            path.append(node)
            
            for neighbor in graph.get(node, []):
                dfs(neighbor, path, visited)
            
            path.pop()
        
        visited = set()
        for node in graph:
            if node not in visited:
                dfs(node, [], visited)
        
        return loops