"""Provider Health Monitor - Tracks provider health, latency, and errors."""

from __future__ import annotations

import asyncio
import time
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any, Optional

from .base import BaseProvider, ProviderRegistry
from ..telemetry import trace_event


@dataclass
class HealthCheckResult:
    """Result of a health check."""
    provider: str
    healthy: bool
    latency_ms: Optional[float] = None
    error: Optional[str] = None
    timestamp: datetime = field(default_factory=datetime.now)
    details: dict[str, Any] = field(default_factory=dict)


@dataclass
class ProviderHealthState:
    """Health state for a single provider."""
    provider: str
    healthy: bool = True
    last_check: Optional[datetime] = None
    consecutive_failures: int = 0
    total_requests: int = 0
    successful_requests: int = 0
    failed_requests: int = 0
    total_latency_ms: float = 0.0
    last_latency_ms: Optional[float] = None
    error_rate: float = 0.0
    avg_latency_ms: float = 0.0
    last_error: Optional[str] = None
    last_error_time: Optional[datetime] = None
    circuit_open: bool = False
    circuit_open_time: Optional[datetime] = None
    
    def record_success(self, latency_ms: float) -> None:
        self.total_requests += 1
        self.successful_requests += 1
        self.total_latency_ms += latency_ms
        self.last_latency_ms = latency_ms
        self.avg_latency_ms = self.total_latency_ms / self.total_requests
        self.error_rate = self.failed_requests / self.total_requests if self.total_requests > 0 else 0
        self.consecutive_failures = 0
        
        # Close circuit if it was open and we're recovering
        if self.circuit_open and self.consecutive_failures == 0:
            self.circuit_open = False
            self.circuit_open_time = None
    
    def record_failure(self, error: str) -> None:
        self.total_requests += 1
        self.failed_requests += 1
        self.error_rate = self.failed_requests / self.total_requests if self.total_requests > 0 else 0
        self.consecutive_failures += 1
        self.last_error = error
        self.last_error_time = datetime.now()
        
        # Open circuit after 5 consecutive failures
        if self.consecutive_failures >= 5:
            self.circuit_open = True
            self.circuit_open_time = datetime.now()
            self.healthy = False
    
    def get_avg_latency(self) -> Optional[float]:
        return self.avg_latency_ms if self.total_requests > 0 else None


class ProviderHealthMonitor:
    """Monitors health of all providers."""
    
    def __init__(
        self,
        registry: ProviderRegistry,
        check_interval_seconds: int = 60,
        failure_threshold: int = 5,
        recovery_threshold: int = 3,
        circuit_breaker_timeout_seconds: int = 60,
    ):
        self.registry = registry
        self.check_interval = check_interval_seconds
        self.failure_threshold = failure_threshold
        self.recovery_threshold = recovery_threshold
        self.circuit_breaker_timeout = circuit_breaker_timeout_seconds
        
        self._states: dict[str, ProviderHealthState] = {}
        self._check_task: Optional[asyncio.Task] = None
        self._running = False
        self._lock = asyncio.Lock()
    
    async def start(self) -> None:
        """Start background health checks."""
        if self._running:
            return
        
        self._running = True
        self._check_task = asyncio.create_task(self._health_check_loop())
        
        # Initialize states for all providers
        for name in self.registry.list_providers():
            self._states[name] = ProviderHealthState(provider=name)
        
        trace_event("health_monitor_started", interval=self.check_interval)
    
    async def stop(self) -> None:
        """Stop background health checks."""
        self._running = False
        if self._check_task:
            self._check_task.cancel()
            try:
                await self._check_task
            except asyncio.CancelledError:
                pass
        trace_event("health_monitor_stopped")
    
    async def _health_check_loop(self) -> None:
        """Background loop for periodic health checks."""
        while self._running:
            try:
                await self.check_all()
            except Exception as e:
                trace_event("health_check_error", error=str(e))
            
            try:
                await asyncio.sleep(self.check_interval)
            except asyncio.CancelledError:
                break
    
    async def check_all(self) -> dict[str, HealthCheckResult]:
        """Check health of all providers."""
        results = {}
        for name in self.registry.list_providers():
            result = await self.check_provider(name)
            results[name] = result
        return results
    
    async def check_provider(self, provider_name: str) -> HealthCheckResult:
        """Check health of a specific provider."""
        provider = self.registry.get_provider(provider_name)
        if not provider:
            return HealthCheckResult(
                provider=provider_name,
                healthy=False,
                error="Provider not found",
            )
        
        start = time.time()
        try:
            # Try to list models as health check
            models = await provider.list_models()
            latency_ms = (time.time() - start) * 1000
            
            result = HealthCheckResult(
                provider=provider_name,
                healthy=True,
                latency_ms=latency_ms,
                details={"models_found": len(models)},
            )
            
            await self._record_result(provider_name, result)
            return result
            
        except Exception as e:
            latency_ms = (time.time() - start) * 1000
            result = HealthCheckResult(
                provider=provider_name,
                healthy=False,
                latency_ms=latency_ms,
                error=str(e),
            )
            
            await self._record_result(provider_name, result)
            return result
    
    async def _record_result(self, provider_name: str, result: HealthCheckResult) -> None:
        """Record health check result."""
        async with self._lock:
            if provider_name not in self._states:
                self._states[provider_name] = ProviderHealthState(provider=provider_name)
            
            state = self._states[provider_name]
            state.last_check = result.timestamp
            
            if result.healthy:
                state.record_success(result.latency_ms or 0)
                state.healthy = True
            else:
                state.record_failure(result.error or "Unknown error")
                state.healthy = False
    
    async def record_request(self, provider_name: str, latency_ms: float, success: bool, error: Optional[str] = None) -> None:
        """Record a request result."""
        async with self._lock:
            if provider_name not in self._states:
                self._states[provider_name] = ProviderHealthState(provider=provider_name)
            
            state = self._states[provider_name]
            
            if success:
                state.record_success(latency_ms)
            else:
                state.record_failure(error or "Request failed")
    
    async def record_error(self, provider_name: str) -> None:
        """Record an error for a provider."""
        await self.record_request(provider_name, 0, False, "Error recorded")
    
    async def is_healthy(self, provider_name: str) -> bool:
        """Check if provider is healthy."""
        async with self._lock:
            state = self._states.get(provider_name)
            if not state:
                return True  # Unknown provider, assume healthy
            
            # Check circuit breaker
            if state.circuit_open:
                if state.circuit_open_time:
                    elapsed = (datetime.now() - state.circuit_open_time).total_seconds()
                    if elapsed > self.circuit_breaker_timeout:
                        # Try to half-open circuit
                        state.circuit_open = False
                        state.circuit_open_time = None
                        return True
                return False
            
            return state.healthy
    
    def get_state(self, provider_name: str) -> Optional[ProviderHealthState]:
        """Get health state for a provider."""
        return self._states.get(provider_name)
    
    def get_all_states(self) -> dict[str, ProviderHealthState]:
        """Get all health states."""
        return dict(self._states)
    
    async def get_avg_latency(self, provider_name: str) -> Optional[float]:
        """Get average latency for a provider."""
        state = self._states.get(provider_name)
        if state:
            return state.get_avg_latency()
        return None
    
    def get_healthy_providers(self) -> list[str]:
        """Get list of healthy provider names."""
        return [
            name for name, state in self._states.items()
            if state.healthy and not state.circuit_open
        ]
    
    def get_unhealthy_providers(self) -> list[str]:
        """Get list of unhealthy provider names."""
        return [
            name for name, state in self._states.items()
            if not state.healthy or state.circuit_open
        ]
    
    def get_stats(self) -> dict[str, Any]:
        """Get health monitor statistics."""
        return {
            "total_providers": len(self._states),
            "healthy": len(self.get_healthy_providers()),
            "unhealthy": len(self.get_unhealthy_providers()),
            "check_interval_seconds": self.check_interval,
            "failure_threshold": self.failure_threshold,
            "circuit_breaker_timeout_seconds": self.circuit_breaker_timeout,
            "states": {
                name: {
                    "healthy": state.healthy,
                    "total_requests": state.total_requests,
                    "error_rate": state.error_rate,
                    "avg_latency_ms": state.avg_latency_ms,
                    "circuit_open": state.circuit_open,
                    "consecutive_failures": state.consecutive_failures,
                }
                for name, state in self._states.items()
            }
        }


async def create_health_monitor(
    registry: ProviderRegistry,
    check_interval_seconds: int = 60,
) -> ProviderHealthMonitor:
    """Factory function to create a health monitor."""
    monitor = ProviderHealthMonitor(registry, check_interval_seconds)
    await monitor.start()
    return monitor