"""Usage Tracker - Tracks token usage and costs per provider, model, and agent."""

from __future__ import annotations

import asyncio
import json
import time
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any, Optional

from .base import ProviderRegistry
from ..telemetry import trace_event


@dataclass
class UsageRecord:
    """A single usage record."""
    timestamp: datetime
    provider: str
    model: str
    agent_id: Optional[str]
    session_id: Optional[str]
    input_tokens: int
    output_tokens: int
    total_tokens: int
    cost_usd: float
    request_id: str
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class UsageSummary:
    """Aggregated usage summary."""
    provider: str
    model: str
    agent_id: Optional[str]
    period_start: datetime
    period_end: datetime
    total_requests: int
    total_input_tokens: int
    total_output_tokens: int
    total_tokens: int
    total_cost_usd: float
    avg_tokens_per_request: float
    avg_cost_per_request: float


class UsageTracker:
    """Tracks token usage and costs across providers, models, and agents."""
    
    def __init__(
        self,
        registry: ProviderRegistry,
        cost_per_million_input: dict[str, float] = None,
        cost_per_million_output: dict[str, float] = None,
        retention_days: int = 30,
    ):
        self.registry = registry
        self.cost_input = cost_per_million_input or {}
        self.cost_output = cost_per_million_output or {}
        self.retention_days = retention_days
        
        self._records: list[UsageRecord] = []
        self._aggregates: dict[str, dict[str, UsageSummary]] = defaultdict(dict)  # agent -> (provider,model) -> summary
        self._lock = asyncio.Lock()
        self._cleanup_task: Optional[asyncio.Task] = None
        self._running = False
    
    async def start(self) -> None:
        """Start background cleanup task."""
        if self._running:
            return
        self._running = True
        self._cleanup_task = asyncio.create_task(self._cleanup_loop())
        trace_event("usage_tracker_started", retention_days=self.retention_days)
    
    async def stop(self) -> None:
        """Stop background cleanup task."""
        self._running = False
        if self._cleanup_task:
            self._cleanup_task.cancel()
            try:
                await self._cleanup_task
            except asyncio.CancelledError:
                pass
        trace_event("usage_tracker_stopped")
    
    async def _cleanup_loop(self) -> None:
        """Periodically clean up old records."""
        while self._running:
            try:
                await asyncio.sleep(3600)  # Every hour
                await self._cleanup_old_records()
            except asyncio.CancelledError:
                break
            except Exception as e:
                trace_event("usage_cleanup_error", error=str(e))
    
    async def _cleanup_old_records(self) -> None:
        """Remove records older than retention period."""
        cutoff = datetime.now() - timedelta(days=self.retention_days)
        async with self._lock:
            self._records = [r for r in self._records if r.timestamp >= cutoff]
    
    def _calculate_cost(self, model: str, input_tokens: int, output_tokens: int) -> float:
        """Calculate cost for a request."""
        input_cost = (input_tokens / 1_000_000) * self.cost_input.get(model, 0)
        output_cost = (output_tokens / 1_000_000) * self.cost_output.get(model, 0)
        return input_cost + output_cost
    
    async def record_usage(
        self,
        provider: str,
        model: str,
        usage: dict[str, int],
        agent_id: Optional[str] = None,
        session_id: Optional[str] = None,
        request_id: Optional[str] = None,
        metadata: Optional[dict[str, Any]] = None,
    ) -> UsageRecord:
        """Record usage from a request."""
        input_tokens = usage.get("prompt_tokens", 0)
        output_tokens = usage.get("completion_tokens", 0)
        total_tokens = usage.get("total_tokens", input_tokens + output_tokens)
        
        cost = self._calculate_cost(model, input_tokens, output_tokens)
        
        record = UsageRecord(
            timestamp=datetime.now(),
            provider=provider,
            model=model,
            agent_id=agent_id,
            session_id=session_id,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            total_tokens=total_tokens,
            cost_usd=cost,
            request_id=request_id or f"req_{int(time.time() * 1000)}",
            metadata=metadata or {},
        )
        
        async with self._lock:
            self._records.append(record)
            await self._update_aggregates(record)
        
        trace_event("usage_recorded",
                   provider=provider,
                   model=model,
                   tokens=total_tokens,
                   cost_usd=cost,
                   agent_id=agent_id)
        
        return record
    
    async def _update_aggregates(self, record: UsageRecord) -> None:
        """Update aggregated summaries."""
        key = f"{record.provider}:{record.model}"
        agent_key = record.agent_id or "unknown"
        
        if key not in self._aggregates[agent_key]:
            self._aggregates[agent_key][key] = UsageSummary(
                provider=record.provider,
                model=record.model,
                agent_id=record.agent_id,
                period_start=record.timestamp,
                period_end=record.timestamp,
                total_requests=0,
                total_input_tokens=0,
                total_output_tokens=0,
                total_tokens=0,
                total_cost_usd=0.0,
                avg_tokens_per_request=0.0,
                avg_cost_per_request=0.0,
            )
        
        summary = self._aggregates[agent_key][key]
        summary.total_requests += 1
        summary.total_input_tokens += record.input_tokens
        summary.total_output_tokens += record.output_tokens
        summary.total_tokens += record.total_tokens
        summary.total_cost_usd += record.cost_usd
        summary.period_end = record.timestamp
        summary.avg_tokens_per_request = summary.total_tokens / summary.total_requests
        summary.avg_cost_per_request = summary.total_cost_usd / summary.total_requests
    
    async def get_usage(
        self,
        agent_id: Optional[str] = None,
        provider: Optional[str] = None,
        model: Optional[str] = None,
        since: Optional[datetime] = None,
        until: Optional[datetime] = None,
    ) -> list[UsageRecord]:
        """Get usage records with filters."""
        async with self._lock:
            records = self._records
            
            if agent_id:
                records = [r for r in records if r.agent_id == agent_id]
            if provider:
                records = [r for r in records if r.provider == provider]
            if model:
                records = [r for r in records if r.model == model]
            if since:
                records = [r for r in records if r.timestamp >= since]
            if until:
                records = [r for r in records if r.timestamp <= until]
            
            return sorted(records, key=lambda r: r.timestamp, reverse=True)
    
    async def get_summary(
        self,
        agent_id: Optional[str] = None,
        since: Optional[datetime] = None,
        until: Optional[datetime] = None,
    ) -> dict[str, Any]:
        """Get aggregated usage summary."""
        async with self._lock:
            records = self._records
            
            if agent_id:
                records = [r for r in records if r.agent_id == agent_id]
            if since:
                records = [r for r in records if r.timestamp >= since]
            if until:
                records = [r for r in records if r.timestamp <= until]
            
            # Aggregate by provider/model
            by_provider_model = defaultdict(lambda: {
                "requests": 0,
                "input_tokens": 0,
                "output_tokens": 0,
                "total_tokens": 0,
                "cost_usd": 0.0,
            })
            
            for r in records:
                key = f"{r.provider}:{r.model}"
                agg = by_provider_model[key]
                agg["requests"] += 1
                agg["input_tokens"] += r.input_tokens
                agg["output_tokens"] += r.output_tokens
                agg["total_tokens"] += r.total_tokens
                agg["cost_usd"] += r.cost_usd
            
            # Aggregate by agent
            by_agent = defaultdict(lambda: {
                "requests": 0,
                "total_tokens": 0,
                "cost_usd": 0.0,
            })
            
            for r in records:
                agent_key = r.agent_id or "unknown"
                agg = by_agent[agent_key]
                agg["requests"] += 1
                agg["total_tokens"] += r.total_tokens
                agg["cost_usd"] += r.cost_usd
            
            total_requests = len(records)
            total_tokens = sum(r.total_tokens for r in records)
            total_cost = sum(r.cost_usd for r in records)
            
            return {
                "total_requests": total_requests,
                "total_tokens": total_tokens,
                "total_cost_usd": total_cost,
                "by_provider_model": dict(by_provider_model),
                "by_agent": dict(by_agent),
                "period": {
                    "since": since.isoformat() if since else None,
                    "until": until.isoformat() if until else None,
                }
            }
    
    async def get_agent_usage(self, agent_id: str) -> dict[str, Any]:
        """Get usage for a specific agent."""
        return await self.get_summary(agent_id=agent_id)
    
    async def get_cost_breakdown(self, agent_id: Optional[str] = None) -> dict[str, float]:
        """Get cost breakdown by provider/model."""
        summary = await self.get_summary(agent_id=agent_id)
        return {
            k: v["cost_usd"] 
            for k, v in summary["by_provider_model"].items()
        }
    
    async def check_budget(
        self,
        agent_id: str,
        max_cost_usd: float,
        period_hours: int = 24,
    ) -> tuple[bool, float, float]:
        """Check if agent is within budget.
        
        Returns:
            (within_budget, current_cost, max_cost)
        """
        since = datetime.now() - timedelta(hours=period_hours)
        summary = await self.get_summary(agent_id=agent_id, since=since)
        current_cost = summary["total_cost_usd"]
        return current_cost < max_cost_usd, current_cost, max_cost_usd
    
    def get_stats(self) -> dict[str, Any]:
        """Get tracker statistics."""
        return {
            "total_records": len(self._records),
            "tracked_agents": len(self._aggregates),
            "retention_days": self.retention_days,
            "cost_models_input": len(self.cost_input),
            "cost_models_output": len(self.cost_output),
        }
    
    async def export_records(self, filepath: str) -> None:
        """Export records to JSON file."""
        async with self._lock:
            data = [
                {
                    "timestamp": r.timestamp.isoformat(),
                    "provider": r.provider,
                    "model": r.model,
                    "agent_id": r.agent_id,
                    "session_id": r.session_id,
                    "input_tokens": r.input_tokens,
                    "output_tokens": r.output_tokens,
                    "total_tokens": r.total_tokens,
                    "cost_usd": r.cost_usd,
                    "request_id": r.request_id,
                    "metadata": r.metadata,
                }
                for r in self._records
            ]
            
            with open(filepath, 'w') as f:
                json.dump(data, f, indent=2)
    
    async def import_records(self, filepath: str) -> int:
        """Import records from JSON file."""
        with open(filepath, 'r') as f:
            data = json.load(f)
        
        count = 0
        async with self._lock:
            for item in data:
                record = UsageRecord(
                    timestamp=datetime.fromisoformat(item["timestamp"]),
                    provider=item["provider"],
                    model=item["model"],
                    agent_id=item.get("agent_id"),
                    session_id=item.get("session_id"),
                    input_tokens=item["input_tokens"],
                    output_tokens=item["output_tokens"],
                    total_tokens=item["total_tokens"],
                    cost_usd=item["cost_usd"],
                    request_id=item["request_id"],
                    metadata=item.get("metadata", {}),
                )
                self._records.append(record)
                await self._update_aggregates(record)
                count += 1
        
        return count


async def create_usage_tracker(
    registry: ProviderRegistry,
    cost_per_million_input: dict[str, float] = None,
    cost_per_million_output: dict[str, float] = None,
) -> UsageTracker:
    """Factory function to create a usage tracker."""
    tracker = UsageTracker(registry, cost_per_million_input, cost_per_million_output)
    await tracker.start()
    return tracker