"""JET ENGINE orchestrator.

High-level orchestration of agent execution, coordinating providers, tools, context, and sessions.
"""

from __future__ import annotations

import asyncio
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, AsyncIterator, Optional

from ..agent import Agent, AgentResponse, AgentSession
from ..config import AgentConfig, OrchestratorConfig
from ..core import ConversationLoop, LoopConfig, LoopResult
from ..core.context import ContextManager, ContextCompressor
from ..core.session import SessionManager, SessionStore, InMemorySessionStore, SessionState
from ..core.turn import TurnManager
from ..providers import ProviderRegistry, get_provider_registry
from ..telemetry import trace_event, trace_span


@dataclass
class OrchestratorStats:
    """Orchestrator execution statistics."""

    total_runs: int = 0
    total_tokens: int = 0
    total_duration_ms: float = 0
    total_errors: int = 0
    active_sessions: int = 0


class Orchestrator:
    """Main orchestrator for agent execution."""

    def __init__(
        self,
        config: Optional[OrchestratorConfig] = None,
        provider_registry: Optional[ProviderRegistry] = None,
        session_store: Optional[SessionStore] = None,
    ):
        self.config = config or OrchestratorConfig()
        self.provider_registry = provider_registry or get_provider_registry()
        self.session_store = session_store or InMemorySessionStore()
        self.session_manager = SessionManager(self.config.session)
        self.context_manager = ContextManager()
        self.context_compressor = ContextCompressor(self.context_manager)
        self.turn_manager = TurnManager()
        self._agents: dict[str, Agent] = {}
        self._stats = OrchestratorStats()

    def register_agent(self, agent: Agent) -> None:
        """Register an agent with the orchestrator."""
        self._agents[agent.config.agent_id] = agent

    def get_agent(self, agent_id: str) -> Optional[Agent]:
        """Get a registered agent by ID."""
        return self._agents.get(agent_id)

    def list_agents(self) -> list[str]:
        """List registered agent IDs."""
        return list(self._agents.keys())

    async def discover_agents(self, agents_dir: Optional[str] = None) -> list[Agent]:
        """Auto-discover and load agents from a directory.
        
        Args:
            agents_dir: Path to agents directory. Defaults to ./agents relative to cwd.
            
        Returns:
            List of loaded agents.
        """
        if agents_dir is None:
            # Default to ./agents relative to current working directory
            agents_dir = Path.cwd() / "agents"
        else:
            agents_dir = Path(agents_dir)
        
        loaded = []
        if agents_dir.exists() and agents_dir.is_dir():
            for agent_subdir in agents_dir.iterdir():
                if agent_subdir.is_dir():
                    config_path = agent_subdir / "config.yaml"
                    if config_path.exists():
                        try:
                            agent = await self.create_agent_from_config(str(config_path))
                            loaded.append(agent)
                            trace_event("agent_auto_discovered", agent_id=agent.config.agent_id, path=str(config_path))
                        except Exception as e:
                            trace_event("agent_discovery_failed", path=str(config_path), error=str(e))
        
        return loaded

    async def create_agent(
        self,
        agent_id: str,
        name: str,
        system_instructions: str,
        default_provider: str = "openai",
        default_model: Optional[str] = None,
        **kwargs,
    ) -> Agent:
        """Create and register a new agent."""
        agent = Agent.create(
            agent_id=agent_id,
            name=name,
            system_instructions=system_instructions,
            default_provider=default_provider,
            default_model=default_model,
            **kwargs,
        )
        self.register_agent(agent)
        return agent

    async def create_agent_from_config(self, config_path: str) -> Agent:
        """Create agent from configuration file."""
        agent = Agent.from_config(config_path)
        self.register_agent(agent)
        return agent

    async def run(
        self,
        agent_id: str,
        message: str,
        *,
        session_id: Optional[str] = None,
        model: Optional[str] = None,
        provider: Optional[str] = None,
        temperature: Optional[float] = None,
        max_tokens: Optional[int] = None,
        stream: bool = False,
        tools: Optional[list[dict[str, Any]]] = None,
    ) -> AgentResponse:
        """Run an agent with a message."""
        agent = self.get_agent(agent_id)
        if not agent:
            raise ValueError(f"Agent '{agent_id}' not found")

        # Create or get session
        if session_id:
            session_data = await self.session_store.load(session_id)
            if session_data:
                agent.session = session_data
            else:
                agent.session = AgentSession(
                    session_id=session_id,
                    agent_id=agent_id,
                )
        else:
            session_id = str(uuid.uuid4())
            agent.session = AgentSession(
                session_id=session_id,
                agent_id=agent_id,
            )

        # Update session manager
        self.session_manager.create_session(agent_id, session_id)
        self.session_manager.set_active_session(session_id)
        self._stats.active_sessions += 1

        trace_event("orchestrator.run.start", agent_id=agent_id, session_id=session_id)

        try:
            if not agent._initialized:
                await agent.initialize()

            # Run with conversation loop for multi-turn support
            loop_config = LoopConfig(
                max_turns=self.config.max_turns,
                max_tokens=max_tokens or self.config.max_tokens,
                temperature=temperature if temperature is not None else self.config.temperature,
                enable_tool_calling=self.config.enable_tool_calling,
                tool_timeout=self.config.tool_timeout,
                parallel_tools=self.config.parallel_tools,
            )

            loop = ConversationLoop(agent, loop_config)
            result = await loop.run(message, max_turns=self.config.max_turns, stream=stream)

            # Update stats
            self._stats.total_runs += 1
            self._stats.total_tokens += result.total_tokens
            self._stats.total_duration_ms += result.total_duration_ms

            # Update session
            self.session_manager.update_session(
                session_id,
                message_count=len(agent.session.messages),
                tokens_used=result.total_tokens,
                duration_ms=result.total_duration_ms,
            )

            # Persist session
            await self.session_store.save(agent.session)

            trace_event("orchestrator.run.complete", agent_id=agent_id, session_id=session_id, tokens=result.total_tokens)

            # Return final response
            return AgentResponse(
                content=result.final_response or "",
                model=model or agent.config.default_model or "",
                provider=provider or agent.config.default_provider,
                usage={"total_tokens": result.total_tokens},
                session_id=session_id,
            )

        except Exception as e:
            self._stats.total_errors += 1
            trace_event("orchestrator.run.error", agent_id=agent_id, session_id=session_id, error=str(e))
            raise

        finally:
            self._stats.active_sessions = max(0, self._stats.active_sessions - 1)

    async def run_stream(
        self,
        agent_id: str,
        message: str,
        *,
        session_id: Optional[str] = None,
        model: Optional[str] = None,
        provider: Optional[str] = None,
        temperature: Optional[float] = None,
        max_tokens: Optional[int] = None,
        tools: Optional[list[dict[str, Any]]] = None,
    ) -> AsyncIterator[str]:
        """Run an agent with streaming response."""
        agent = self.get_agent(agent_id)
        if not agent:
            raise ValueError(f"Agent '{agent_id}' not found")

        if not agent._initialized:
            await agent.initialize()

        async for chunk in agent.run_stream(
            message,
            model=model,
            provider=provider,
            temperature=temperature,
            max_tokens=max_tokens,
            tools=tools,
        ):
            yield chunk

    async def run_loop(
        self,
        agent_id: str,
        message: str,
        *,
        session_id: Optional[str] = None,
        max_turns: Optional[int] = None,
        stream: bool = False,
    ) -> LoopResult:
        """Run agent with full conversation loop."""
        agent = self.get_agent(agent_id)
        if not agent:
            raise ValueError(f"Agent '{agent_id}' not found")

        if not agent._initialized:
            await agent.initialize()

        loop_config = LoopConfig(
            max_turns=max_turns or self.config.max_turns,
            max_tokens=self.config.max_tokens,
            temperature=self.config.temperature,
            enable_tool_calling=self.config.enable_tool_calling,
            tool_timeout=self.config.tool_timeout,
            parallel_tools=self.config.parallel_tools,
        )

        loop = ConversationLoop(agent, loop_config)
        return await loop.run(message, max_turns=max_turns, stream=stream)

    def get_stats(self) -> OrchestratorStats:
        """Get orchestrator statistics."""
        return self._stats

    async def close(self) -> None:
        """Close orchestrator and all agents."""
        for agent in self._agents.values():
            await agent.close()
        self._agents.clear()


async def create_orchestrator(
    config: Optional[OrchestratorConfig] = None,
    provider_registry: Optional[ProviderRegistry] = None,
    session_store: Optional[SessionStore] = None,
) -> Orchestrator:
    """Factory function to create an orchestrator."""
    return Orchestrator(config, provider_registry, session_store)


__all__ = [
    "Orchestrator",
    "OrchestratorStats",
    "create_orchestrator",
]