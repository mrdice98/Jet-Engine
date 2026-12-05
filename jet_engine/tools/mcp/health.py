"""MCP Health Monitor - Monitors MCP server health."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Optional

from .client import MCPClient
from ...telemetry import trace_event


@dataclass
class MCPHealthState:
    """Health state for an MCP server."""
    server_name: str
    healthy: bool = True
    last_check: Optional[datetime] = None
    consecutive_failures: int = 0
    total_checks: int = 0
    successful_checks: int = 0
    last_error: Optional[str] = None
    last_latency_ms: Optional[float] = None
    avg_latency_ms: float = 0.0
    tools_count: int = 0
    resources_count: int = 0
    prompts_count: int = 0
    metadata: dict[str, Any] = field(default_factory=dict)
    
    def record_success(self, latency_ms: float, tools: int = 0, resources: int = 0, prompts: int = 0) -> None:
        self.total_checks += 1
        self.successful_checks += 1
        self.consecutive_failures = 0
        self.last_latency_ms = latency_ms
        self.avg_latency_ms = (
            (self.avg_latency_ms * (self.total_checks - 1) + latency_ms) / self.total_checks
        )
        self.tools_count = tools
        self.resources_count = resources
        self.prompts_count = prompts
        self.healthy = True
        self.last_error = None
    
    def record_failure(self, error: str) -> None:
        self.total_checks += 1
        self.consecutive_failures += 1
        self.last_error = error
        
        if self.consecutive_failures >= 3:
            self.healthy = False


class MCPHealthMonitor:
    """Monitors health of MCP servers."""
    
    def __init__(
        self,
        check_interval_seconds: int = 60,
        failure_threshold: int = 3,
        timeout_seconds: float = 10.0,
    ):
        self.check_interval = check_interval_seconds
        self.failure_threshold = failure_threshold
        self.timeout = timeout_seconds
        
        self._states: dict[str, MCPHealthState] = {}
        self._clients: dict[str, MCPClient] = {}
        self._check_tasks: dict[str, asyncio.Task] = {}
        self._running = False
    
    async def start_monitoring(self, server_name: str, client: MCPClient) -> None:
        """Start monitoring a server."""
        self._clients[server_name] = client
        
        if server_name not in self._states:
            self._states[server_name] = MCPHealthState(server_name=server_name)
        
        if self._running and server_name not in self._check_tasks:
            self._check_tasks[server_name] = asyncio.create_task(
                self._monitor_loop(server_name)
            )
    
    async def stop_monitoring(self, server_name: str) -> None:
        """Stop monitoring a server."""
        task = self._check_tasks.pop(server_name, None)
        if task:
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass
        
        self._clients.pop(server_name, None)
    
    async def start(self) -> None:
        """Start the monitor."""
        self._running = True
        for server_name in self._clients:
            if server_name not in self._check_tasks:
                self._check_tasks[server_name] = asyncio.create_task(
                    self._monitor_loop(server_name)
                )
        trace_event("mcp_health_monitor_started", interval=self.check_interval)
    
    async def stop(self) -> None:
        """Stop the monitor."""
        self._running = False
        for task in self._check_tasks.values():
            task.cancel()
        for task in self._check_tasks.values():
            try:
                await task
            except asyncio.CancelledError:
                pass
        self._check_tasks.clear()
        trace_event("mcp_health_monitor_stopped")
    
    async def _monitor_loop(self, server_name: str) -> None:
        """Background monitoring loop for a server."""
        while self._running:
            try:
                await self.check_server(server_name)
            except asyncio.CancelledError:
                break
            except Exception as e:
                trace_event("mcp_health_check_error", server=server_name, error=str(e))
            
            try:
                await asyncio.sleep(self.check_interval)
            except asyncio.CancelledError:
                break
    
    async def check_server(self, server_name: str) -> MCPHealthState:
        """Check health of a specific server."""
        client = self._clients.get(server_name)
        state = self._states.get(server_name)
        
        if not state:
            state = MCPHealthState(server_name=server_name)
            self._states[server_name] = state
        
        if not client:
            state.record_failure("Client not available")
            return state
        
        if not client.is_connected:
            state.record_failure("Not connected")
            return state
        
        start = datetime.utcnow()
        try:
            # Try to list tools as health check
            tools = client.get_tools()
            resources = client.get_resources()
            prompts = client.get_prompts()
            
            latency_ms = (datetime.utcnow() - start).total_seconds() * 1000
            state.record_success(latency_ms, len(tools), len(resources), len(prompts))
            state.last_check = datetime.utcnow()
            
        except Exception as e:
            latency_ms = (datetime.utcnow() - start).total_seconds() * 1000
            state.record_failure(str(e))
            state.last_check = datetime.utcnow()
        
        return state
    
    async def check_all(self) -> dict[str, MCPHealthState]:
        """Check all monitored servers."""
        results = {}
        for server_name in self._clients:
            results[server_name] = await self.check_server(server_name)
        return results
    
    def get_state(self, server_name: str) -> Optional[MCPHealthState]:
        """Get health state for a server."""
        return self._states.get(server_name)
    
    def get_all_states(self) -> dict[str, MCPHealthState]:
        """Get all health states."""
        return dict(self._states)
    
    def get_healthy_servers(self) -> list[str]:
        """Get list of healthy server names."""
        return [
            name for name, state in self._states.items()
            if state.healthy
        ]
    
    def get_unhealthy_servers(self) -> list[str]:
        """Get list of unhealthy server names."""
        return [
            name for name, state in self._states.items()
            if not state.healthy
        ]
    
    def get_stats(self) -> dict[str, Any]:
        """Get monitor statistics."""
        return {
            "total_servers": len(self._states),
            "healthy": len(self.get_healthy_servers()),
            "unhealthy": len(self.get_unhealthy_servers()),
            "check_interval_seconds": self.check_interval,
            "failure_threshold": self.failure_threshold,
            "states": {
                name: {
                    "healthy": state.healthy,
                    "last_check": state.last_check.isoformat() if state.last_check else None,
                    "consecutive_failures": state.consecutive_failures,
                    "avg_latency_ms": state.avg_latency_ms,
                    "tools_count": state.tools_count,
                    "resources_count": state.resources_count,
                    "prompts_count": state.prompts_count,
                }
                for name, state in self._states.items()
            }
        }


async def create_mcp_health_monitor(
    check_interval_seconds: int = 60,
) -> MCPHealthMonitor:
    """Factory to create MCP health monitor."""
    monitor = MCPHealthMonitor(check_interval_seconds)
    await monitor.start()
    return monitor