"""Agent Registry - Manages agent discovery and capabilities."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Optional

from ..agent import Agent
from ..telemetry import trace_event


@dataclass
class AgentCapability:
    """A capability an agent provides."""
    name: str
    description: str
    input_schema: dict[str, Any] = field(default_factory=dict)
    output_schema: dict[str, Any] = field(default_factory=dict)
    required_permissions: list[str] = field(default_factory=list)
    tags: list[str] = field(default_factory=list)


@dataclass
class AgentInfo:
    """Information about a registered agent."""
    agent_id: str
    name: str
    description: str
    capabilities: list[AgentCapability] = field(default_factory=list)
    status: str = "unknown"  # healthy, degraded, offline
    last_heartbeat: Optional[datetime] = None
    metadata: dict[str, Any] = field(default_factory=dict)
    registered_at: datetime = field(default_factory=datetime.utcnow)


class AgentRegistry:
    """Registry for agent discovery and capability advertisement."""
    
    def __init__(self):
        self._agents: dict[str, AgentInfo] = {}
        self._agent_instances: dict[str, Agent] = {}
        self._health_check_interval = 30
        self._running = False
        self._health_task: Optional[asyncio.Task] = None
    
    def register_agent(
        self,
        agent: Agent,
        name: Optional[str] = None,
        description: str = "",
        capabilities: Optional[list[AgentCapability]] = None,
        metadata: Optional[dict[str, Any]] = None,
    ) -> AgentInfo:
        """Register an agent."""
        agent_id = agent.config.agent_id
        
        info = AgentInfo(
            agent_id=agent_id,
            name=name or agent.config.name,
            description=description or agent.config.system_instructions[:200] if agent.config.system_instructions else "",
            capabilities=capabilities or [],
            metadata=metadata or {},
        )
        
        self._agents[agent_id] = info
        self._agent_instances[agent_id] = agent
        
        trace_event("agent_registered", agent_id=agent_id, name=info.name)
        return info
    
    def unregister_agent(self, agent_id: str) -> bool:
        """Unregister an agent."""
        if agent_id in self._agents:
            del self._agents[agent_id]
            self._agent_instances.pop(agent_id, None)
            trace_event("agent_unregistered", agent_id=agent_id)
            return True
        return False
    
    def get_agent_info(self, agent_id: str) -> Optional[AgentInfo]:
        """Get agent information."""
        return self._agents.get(agent_id)
    
    def get_agent_instance(self, agent_id: str) -> Optional[Agent]:
        """Get agent instance."""
        return self._agent_instances.get(agent_id)
    
    def list_agents(
        self,
        status: Optional[str] = None,
        capability: Optional[str] = None,
    ) -> list[AgentInfo]:
        """List registered agents."""
        agents = list(self._agents.values())
        
        if status:
            agents = [a for a in agents if a.status == status]
        
        if capability:
            agents = [
                a for a in agents
                if any(c.name == capability for c in a.capabilities)
            ]
        
        return agents
    
    def find_agents_by_capability(self, capability: str) -> list[AgentInfo]:
        """Find agents that provide a specific capability."""
        return [
            a for a in self._agents.values()
            if any(c.name == capability for c in a.capabilities)
        ]
    
    def update_heartbeat(self, agent_id: str) -> None:
        """Update agent heartbeat."""
        if agent_id in self._agents:
            self._agents[agent_id].last_heartbeat = datetime.utcnow()
            self._agents[agent_id].status = "healthy"
    
    def update_status(self, agent_id: str, status: str) -> None:
        """Update agent status."""
        if agent_id in self._agents:
            self._agents[agent_id].status = status
    
    async def start_health_monitoring(self) -> None:
        """Start background health monitoring."""
        if self._running:
            return
        
        self._running = True
        self._health_task = asyncio.create_task(self._health_check_loop())
        trace_event("agent_registry_health_monitoring_started")
    
    async def stop_health_monitoring(self) -> None:
        """Stop background health monitoring."""
        self._running = False
        if self._health_task:
            self._health_task.cancel()
            try:
                await self._health_task
            except asyncio.CancelledError:
                pass
        trace_event("agent_registry_health_monitoring_stopped")
    
    async def _health_check_loop(self) -> None:
        """Periodic health check loop."""
        while self._running:
            try:
                await self._check_agent_health()
            except Exception as e:
                trace_event("agent_health_check_error", error=str(e))
            
            try:
                await asyncio.sleep(self._health_check_interval)
            except asyncio.CancelledError:
                break
    
    async def _check_agent_health(self) -> None:
        """Check health of all agents."""
        now = datetime.utcnow()
        for agent_id, info in self._agents.items():
            if info.last_heartbeat:
                elapsed = (now - info.last_heartbeat).total_seconds()
                if elapsed > self._health_check_interval * 3:
                    info.status = "offline"
                elif elapsed > self._health_check_interval:
                    info.status = "degraded"
    
    def get_stats(self) -> dict[str, Any]:
        """Get registry statistics."""
        statuses = {}
        for info in self._agents.values():
            statuses[info.status] = statuses.get(info.status, 0) + 1
        
        all_capabilities = set()
        for info in self._agents.values():
            for cap in info.capabilities:
                all_capabilities.add(cap.name)
        
        return {
            "total_agents": len(self._agents),
            "by_status": statuses,
            "capabilities": list(all_capabilities),
        }


async def create_agent_registry() -> AgentRegistry:
    """Factory to create agent registry."""
    registry = AgentRegistry()
    await registry.start_health_monitoring()
    return registry