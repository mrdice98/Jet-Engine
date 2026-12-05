"""JET ENGINE provider abstraction.

Defines the unified interface for all LLM providers.
"""

from __future__ import annotations

import abc
from dataclasses import dataclass, field
from typing import Any, AsyncIterator, Optional
from enum import Enum


class ProviderCapability(Enum):
    """Capabilities that a provider may support."""

    CHAT_COMPLETION = "chat_completion"
    STREAMING = "streaming"
    TOOL_CALLING = "tool_calling"
    VISION = "vision"
    REASONING = "reasoning"
    STRUCTURED_OUTPUT = "structured_output"
    MODEL_DISCOVERY = "model_discovery"
    EMBEDDINGS = "embeddings"


@dataclass
class ModelInfo:
    """Information about a model provided by a provider."""

    id: str
    name: str
    provider: str
    capabilities: list[ProviderCapability] = field(default_factory=list)
    context_window: int = 4096
    max_output_tokens: int = 4096
    supports_streaming: bool = True
    supports_tools: bool = False
    supports_vision: bool = False
    supports_reasoning: bool = False
    pricing_input_per_million: Optional[float] = None
    pricing_output_per_million: Optional[float] = None
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class ChatMessage:
    """A chat message in the conversation."""

    role: str  # system, user, assistant, tool
    content: Optional[str] = None
    name: Optional[str] = None
    tool_calls: Optional[list[dict[str, Any]]] = None
    tool_call_id: Optional[str] = None
    images: Optional[list[dict[str, Any]]] = None
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class ToolDefinition:
    """Definition of a tool that can be called by the model."""

    name: str
    description: str
    parameters: dict[str, Any]  # JSON Schema
    strict: bool = False


@dataclass
class ChatCompletionRequest:
    """Request for chat completion."""

    model: str
    messages: list[ChatMessage]
    tools: Optional[list[ToolDefinition]] = None
    tool_choice: Optional[str | dict[str, Any]] = None
    temperature: float = 0.7
    top_p: float = 1.0
    max_tokens: Optional[int] = None
    stream: bool = False
    stop: Optional[list[str]] = None
    presence_penalty: float = 0.0
    frequency_penalty: float = 0.0
    response_format: Optional[dict[str, Any]] = None
    extra_params: dict[str, Any] = field(default_factory=dict)


@dataclass
class ChatCompletionResponse:
    """Response from chat completion."""

    id: str
    model: str
    choices: list[dict[str, Any]]
    usage: Optional[dict[str, int]] = None
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class ChatCompletionChunk:
    """A chunk of a streaming chat completion response."""

    id: str
    model: str
    choices: list[dict[str, Any]]
    usage: Optional[dict[str, int]] = None


class BaseProvider(abc.ABC):
    """Abstract base class for LLM providers."""

    def __init__(
        self,
        name: str,
        api_key: Optional[str] = None,
        base_url: Optional[str] = None,
        organization: Optional[str] = None,
        timeout: float = 60.0,
        max_retries: int = 3,
        extra_headers: Optional[dict[str, str]] = None,
        extra_params: Optional[dict[str, Any]] = None,
    ):
        self.name = name
        self.api_key = api_key
        self.base_url = base_url
        self.organization = organization
        self.timeout = timeout
        self.max_retries = max_retries
        self.extra_headers = extra_headers or {}
        self.extra_params = extra_params or {}
        self._models: dict[str, ModelInfo] = {}
        self._models_loaded = False

    @property
    @abc.abstractmethod
    def supported_capabilities(self) -> list[ProviderCapability]:
        """Return list of capabilities this provider supports."""
        pass

    @abc.abstractmethod
    async def chat_completion(
        self, request: ChatCompletionRequest
    ) -> ChatCompletionResponse:
        """Perform a non-streaming chat completion."""
        pass

    @abc.abstractmethod
    async def chat_completion_stream(
        self, request: ChatCompletionRequest
    ) -> AsyncIterator[ChatCompletionChunk]:
        """Perform a streaming chat completion."""
        pass

    @abc.abstractmethod
    async def list_models(self) -> list[ModelInfo]:
        """List available models from the provider."""
        pass

    async def get_model(self, model_id: str) -> Optional[ModelInfo]:
        """Get model information by ID."""
        models = await self.list_models()
        for model in models:
            if model.id == model_id:
                return model
        return None

    def supports_capability(self, capability: ProviderCapability) -> bool:
        """Check if provider supports a capability."""
        return capability in self.supported_capabilities

    def validate_request(self, request: ChatCompletionRequest) -> list[str]:
        """Validate a request against provider capabilities. Returns list of errors."""
        errors = []

        if request.tools and not self.supports_capability(ProviderCapability.TOOL_CALLING):
            errors.append(f"Provider {self.name} does not support tool calling")

        if request.stream and not self.supports_capability(ProviderCapability.STREAMING):
            errors.append(f"Provider {self.name} does not support streaming")

        if any(msg.images for msg in request.messages) and not self.supports_capability(
            ProviderCapability.VISION
        ):
            errors.append(f"Provider {self.name} does not support vision")

        return errors

    @abc.abstractmethod
    async def close(self) -> None:
        """Close any open connections."""
        pass

    def __repr__(self) -> str:
        return f"{self.__class__.__name__}(name={self.name!r})"


class ProviderRegistry:
    """Registry for managing provider instances."""

    def __init__(self):
        self._providers: dict[str, BaseProvider] = {}
        self._provider_classes: dict[str, type[BaseProvider]] = {}

    def register_provider_class(
        self, name: str, provider_class: type[BaseProvider]
    ) -> None:
        """Register a provider class for later instantiation."""
        self._provider_classes[name.lower()] = provider_class

    def register_provider(self, provider: BaseProvider) -> None:
        """Register a provider instance."""
        self._providers[provider.name.lower()] = provider

    def get_provider(self, name: str) -> Optional[BaseProvider]:
        """Get a provider by name."""
        return self._providers.get(name.lower())

    def get_or_create_provider(
        self, name: str, config: Optional[dict[str, Any]] = None
    ) -> BaseProvider:
        """Get existing provider or create new one from config."""
        name_lower = name.lower()
        if name_lower in self._providers:
            return self._providers[name_lower]

        if name_lower not in self._provider_classes:
            raise ValueError(f"Unknown provider: {name}")

        if config is None:
            config = {}

        provider_class = self._provider_classes[name_lower]
        provider = provider_class(name=name, **config)
        self._providers[name_lower] = provider
        return provider

    def list_providers(self) -> list[str]:
        """List all registered provider names."""
        return list(self._providers.keys())

    def list_available_provider_classes(self) -> list[str]:
        """List all available provider class names."""
        return list(self._provider_classes.keys())

    async def close_all(self) -> None:
        """Close all provider connections."""
        for provider in self._providers.values():
            await provider.close()
        self._providers.clear()

    def __contains__(self, name: str) -> bool:
        return name.lower() in self._providers

    def __len__(self) -> int:
        return len(self._providers)


# Global provider registry instance
_provider_registry: Optional[ProviderRegistry] = None


def get_provider_registry() -> ProviderRegistry:
    """Get the global provider registry."""
    global _provider_registry
    if _provider_registry is None:
        _provider_registry = ProviderRegistry()
    return _provider_registry


def set_provider_registry(registry: ProviderRegistry) -> None:
    """Set the global provider registry."""
    global _provider_registry
    _provider_registry = registry