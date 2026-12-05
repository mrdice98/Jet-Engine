"""JET ENGINE main Agent class.

Provides the high-level interface for running agents.
"""

from __future__ import annotations

import asyncio
import uuid
from dataclasses import dataclass, field
from typing import Any, AsyncIterator, Optional

from .config import AgentConfig, load_config
from .exceptions import (
    AgentInitializationError,
    AgentRuntimeError,
    ConfigurationError,
    ProviderError,
    ValidationError,
)
from .providers import (
    BaseProvider,
    ChatCompletionRequest,
    ChatMessage,
    ModelInfo,
    ProviderRegistry,
    get_provider_registry,
)
from .telemetry import get_logger, trace_event
from .runtime import (
    AutonomousAgentLoop,
    AutonomousLoopConfig,
    AutonomousLoopResult,
    CancellationToken,
)


@dataclass
class AgentResponse:
    """Response from agent execution."""

    content: str
    model: str
    provider: str
    usage: Optional[dict[str, int]] = None
    metadata: dict[str, Any] = field(default_factory=dict)
    session_id: Optional[str] = None


@dataclass
class AgentSession:
    """Represents an agent session."""

    session_id: str
    agent_id: str
    messages: list[ChatMessage] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)
    created_at: float = field(default_factory=lambda: __import__("time").time())
    updated_at: float = field(default_factory=lambda: __import__("time").time())


class Agent:
    """Main JET ENGINE Agent class.

    Example:
        agent = Agent.from_config("agents/luma/agent.yaml")
        response = await agent.run("Analyze the current market.")
    """

    def __init__(
        self,
        config: AgentConfig,
        provider_registry: Optional[ProviderRegistry] = None,
        session: Optional[AgentSession] = None,
    ):
        self.config = config
        self.provider_registry = provider_registry or get_provider_registry()
        self.session = session or AgentSession(
            session_id=str(uuid.uuid4()),
            agent_id=config.agent_id,
        )
        self._provider: Optional[BaseProvider] = None
        self._initialized = False
        self._logger = get_logger(__name__)

    @classmethod
    def from_config(cls, config_path: str) -> Agent:
        """Create agent from configuration file."""
        config = load_config(config_path)
        return cls(config)

    @classmethod
    def from_config_dict(cls, config_dict: dict[str, Any]) -> Agent:
        """Create agent from configuration dictionary."""
        from .config import AgentConfig
        config = AgentConfig.from_dict(config_dict)
        return cls(config)

    @classmethod
    def create(
        cls,
        agent_id: str,
        name: str,
        system_instructions: str,
        default_provider: str = "openai",
        default_model: Optional[str] = None,
        **kwargs,
    ) -> Agent:
        """Create agent programmatically."""
        from .config import create_agent_config
        config = create_agent_config(
            agent_id=agent_id,
            name=name,
            system_instructions=system_instructions,
            default_provider=default_provider,
            default_model=default_model,
            **kwargs,
        )
        return cls(config)

    async def initialize(self) -> None:
        """Initialize the agent and its provider."""
        if self._initialized:
            return

        # Validate configuration
        errors = self.config.validate()
        if errors:
            raise ConfigurationError(f"Invalid configuration: {errors}")

        # Initialize provider
        await self._initialize_provider()

        # Add system instructions to session
        if self.config.system_instructions:
            self.session.messages.insert(0, ChatMessage(
                role="system",
                content=self.config.system_instructions,
            ))

        self._initialized = True
        trace_event("agent_initialized", agent_id=self.config.agent_id, session_id=self.session.session_id)

    async def _initialize_provider(self) -> None:
        """Initialize the default provider."""
        provider_config = self.config.get_provider(self.config.default_provider)

        # Get or create provider
        provider = self.provider_registry.get_or_create_provider(
            self.config.default_provider,
            {
                "api_key": provider_config.api_key,
                "base_url": provider_config.base_url,
                "organization": provider_config.organization,
                "timeout": provider_config.timeout,
                "max_retries": provider_config.max_retries,
                "extra_headers": provider_config.extra_headers,
                "extra_params": provider_config.extra_params,
            },
        )

        # Verify model is available
        model = await provider.get_model(self.config.default_model or provider_config.default_model or "")
        if model is None and provider_config.default_model:
            # Try to list models to populate cache
            await provider.list_models()
            model = await provider.get_model(provider_config.default_model)

        if model is None:
            self._logger.warning(
                f"Model '{self.config.default_model or provider_config.default_model}' "
                f"not found in provider '{self.config.default_provider}', "
                f"will use as-is"
            )

        self._provider = provider

    @property
    def provider(self) -> BaseProvider:
        """Get the current provider."""
        if self._provider is None:
            raise AgentRuntimeError("Agent not initialized. Call initialize() first.")
        return self._provider

    async def run(
        self,
        message: str,
        *,
        model: Optional[str] = None,
        provider: Optional[str] = None,
        temperature: Optional[float] = None,
        max_tokens: Optional[int] = None,
        stream: bool = False,
        tools: Optional[list[dict[str, Any]]] = None,
    ) -> AgentResponse:
        """Run the agent with a single message.

        Args:
            message: User message to process
            model: Override default model
            provider: Override default provider
            temperature: Override temperature
            max_tokens: Override max tokens
            stream: Whether to stream response
            tools: Optional tools to make available

        Returns:
            AgentResponse with the model's response
        """
        if not self._initialized:
            await self.initialize()

        # Switch provider if requested
        if provider and provider != self.config.default_provider:
            await self._switch_provider(provider)

        # Add user message to session
        user_message = ChatMessage(role="user", content=message)
        self.session.messages.append(user_message)

        # Build request
        request = ChatCompletionRequest(
            model=model or self.config.default_model or self.provider.get_model("").id if self.provider.get_model("") else "",
            messages=self.session.messages,
            temperature=temperature if temperature is not None else 0.7,
            max_tokens=max_tokens,
            stream=stream,
            tools=tools,
        )

        trace_event("agent_run_start", session_id=self.session.session_id, model=request.model)

        try:
            if stream:
                # For streaming, we collect the full response
                full_content = ""
                async for chunk in self.provider.chat_completion_stream(request):
                    if chunk.choices:
                        delta = chunk.choices[0].get("delta", {})
                        if "content" in delta:
                            full_content += delta["content"]

                response = AgentResponse(
                    content=full_content,
                    model=request.model,
                    provider=self.config.default_provider,
                    session_id=self.session.session_id,
                )
            else:
                completion = await self.provider.chat_completion(request)
                content = ""
                if completion.choices:
                    choice = completion.choices[0]
                    if "message" in choice:
                        content = choice["message"].get("content", "") or ""
                    elif "delta" in choice:
                        content = choice["delta"].get("content", "") or ""

                response = AgentResponse(
                    content=content,
                    model=completion.model,
                    provider=self.config.default_provider,
                    usage=completion.usage,
                    metadata=completion.metadata,
                    session_id=self.session.session_id,
                )

            # Add assistant response to session
            if response.content:
                self.session.messages.append(ChatMessage(
                    role="assistant",
                    content=response.content,
                ))

            self.session.updated_at = __import__("time").time()
            trace_event("agent_run_complete", session_id=self.session.session_id)

            return response

        except Exception as e:
            trace_event("agent_run_error", session_id=self.session.session_id, error=str(e))
            raise AgentRuntimeError(f"Agent execution failed: {e}") from e

    async def run_stream(
        self,
        message: str,
        *,
        model: Optional[str] = None,
        provider: Optional[str] = None,
        temperature: Optional[float] = None,
        max_tokens: Optional[int] = None,
        tools: Optional[list[dict[str, Any]]] = None,
    ) -> AsyncIterator[str]:
        """Run the agent with streaming response.

        Yields:
            Content chunks as they arrive
        """
        if not self._initialized:
            await self.initialize()

        if provider and provider != self.config.default_provider:
            await self._switch_provider(provider)

        user_message = ChatMessage(role="user", content=message)
        self.session.messages.append(user_message)

        request = ChatCompletionRequest(
            model=model or self.config.default_model or "",
            messages=self.session.messages,
            temperature=temperature if temperature is not None else 0.7,
            max_tokens=max_tokens,
            stream=True,
            tools=tools,
        )

        trace_event("agent_stream_start", session_id=self.session.session_id)

        full_content = ""
        try:
            async for chunk in self.provider.chat_completion_stream(request):
                if chunk.choices:
                    delta = chunk.choices[0].get("delta", {})
                    if "content" in delta and delta["content"]:
                        full_content += delta["content"]
                        yield delta["content"]

            # Add complete response to session
            if full_content:
                self.session.messages.append(ChatMessage(
                    role="assistant",
                    content=full_content,
                ))

            self.session.updated_at = __import__("time").time()
            trace_event("agent_stream_complete", session_id=self.session.session_id)

        except Exception as e:
            trace_event("agent_stream_error", session_id=self.session.session_id, error=str(e))
            raise AgentRuntimeError(f"Agent streaming failed: {e}") from e

    async def run_autonomous(
        self,
        task: str,
        *,
        config: Optional[AutonomousLoopConfig] = None,
        max_iterations: Optional[int] = None,
        stream: bool = False,
        cancellation_token: Optional[CancellationToken] = None,
    ) -> AutonomousLoopResult:
        """Run the agent autonomously on a complex task.
        
        This method uses the AutonomousAgentLoop which provides:
        - Task planning and decomposition
        - Iterative reasoning with explicit phases
        - Tool selection and execution
        - Completion detection
        - Error recovery and replanning
        - Token, cost, iteration, and time budgets
        - Cooperative cancellation
        - Detailed execution traces
        
        Args:
            task: The task description for the agent to accomplish
            config: Optional autonomous loop configuration
            max_iterations: Override max iterations
            stream: Whether to stream responses
            cancellation_token: Optional cancellation token
            
        Returns:
            AutonomousLoopResult with execution details, trace, and final response
        """
        if not self._initialized:
            await self.initialize()
        
        # Create autonomous loop
        loop = AutonomousAgentLoop(
            agent=self,
            config=config,
            cancellation_token=cancellation_token,
        )
        
        trace_event("agent_autonomous_start", session_id=self.session.session_id, task=task)
        
        try:
            result = await loop.run(task, max_iterations=max_iterations, stream=stream)
            
            trace_event("agent_autonomous_complete", 
                       session_id=self.session.session_id,
                       completed=result.completed,
                       total_turns=len(result.turns),
                       total_tokens=result.total_tokens)
            
            return result
            
        except Exception as e:
            trace_event("agent_autonomous_error", session_id=self.session.session_id, error=str(e))
            raise AgentRuntimeError(f"Autonomous execution failed: {e}") from e
        
        finally:
            await loop.close()

    async def _switch_provider(self, provider_name: str) -> None:
        """Switch to a different provider."""
        if provider_name not in self.config.providers:
            raise ProviderError(f"Provider '{provider_name}' not configured")

        provider_config = self.config.providers[provider_name]
        provider = self.provider_registry.get_or_create_provider(
            provider_name,
            {
                "api_key": provider_config.api_key,
                "base_url": provider_config.base_url,
                "organization": provider_config.organization,
                "timeout": provider_config.timeout,
                "max_retries": provider_config.max_retries,
                "extra_headers": provider_config.extra_headers,
                "extra_params": provider_config.extra_params,
            },
        )

        self._provider = provider
        self.config.default_provider = provider_name

    def get_session(self) -> AgentSession:
        """Get the current session."""
        return self.session

    def get_history(self) -> list[ChatMessage]:
        """Get conversation history."""
        return self.session.messages.copy()

    def clear_history(self, keep_system: bool = True) -> None:
        """Clear conversation history."""
        if keep_system and self.session.messages and self.session.messages[0].role == "system":
            system_msg = self.session.messages[0]
            self.session.messages = [system_msg]
        else:
            self.session.messages = []

    def set_system_instructions(self, instructions: str) -> None:
        """Update system instructions."""
        self.config.system_instructions = instructions
        if self.session.messages and self.session.messages[0].role == "system":
            self.session.messages[0] = ChatMessage(role="system", content=instructions)
        else:
            self.session.messages.insert(0, ChatMessage(role="system", content=instructions))

    async def close(self) -> None:
        """Close the agent and its provider."""
        if self._provider:
            await self._provider.close()
            self._provider = None
        self._initialized = False
        trace_event("agent_closed", agent_id=self.config.agent_id, session_id=self.session.session_id)

    async def __aenter__(self) -> Agent:
        await self.initialize()
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb) -> None:
        await self.close()


async def create_agent(config_path: str) -> Agent:
    """Factory function to create and initialize an agent."""
    agent = Agent.from_config(config_path)
    await agent.initialize()
    return agent