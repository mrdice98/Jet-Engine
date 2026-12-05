"""JET ENGINE provider model metadata.

Simplified model metadata system extracted from Hermes model_metadata.py.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Optional


@dataclass
class ModelMetadata:
    """Metadata for a model."""

    id: str
    provider: str
    display_name: str
    context_window: int = 4096
    max_output_tokens: int = 4096
    capabilities: list[str] = field(default_factory=list)
    pricing_input_per_million: Optional[float] = None
    pricing_output_per_million: Optional[float] = None
    description: str = ""
    release_date: Optional[str] = None
    deprecated: bool = False
    metadata: dict[str, Any] = field(default_factory=dict)

    def supports_capability(self, capability: str) -> bool:
        """Check if model supports a capability."""
        return capability in self.capabilities

    def estimate_cost(self, input_tokens: int, output_tokens: int) -> Optional[float]:
        """Estimate cost in USD for given token counts."""
        if self.pricing_input_per_million is None or self.pricing_output_per_million is None:
            return None
        input_cost = (input_tokens / 1_000_000) * self.pricing_input_per_million
        output_cost = (output_tokens / 1_000_000) * self.pricing_output_per_million
        return input_cost + output_cost


class ModelMetadataRegistry:
    """Registry for model metadata."""

    def __init__(self):
        self._models: dict[str, ModelMetadata] = {}
        self._provider_models: dict[str, list[str]] = {}

    def register(self, metadata: ModelMetadata) -> None:
        """Register model metadata."""
        key = f"{metadata.provider}/{metadata.id}"
        self._models[key] = metadata

        if metadata.provider not in self._provider_models:
            self._provider_models[metadata.provider] = []
        if metadata.id not in self._provider_models[metadata.provider]:
            self._provider_models[metadata.provider].append(metadata.id)

    def get(self, provider: str, model_id: str) -> Optional[ModelMetadata]:
        """Get model metadata by provider and ID."""
        return self._models.get(f"{provider}/{model_id}")

    def get_by_id(self, model_id: str) -> list[ModelMetadata]:
        """Get all models with given ID across providers."""
        return [m for k, m in self._models.items() if k.endswith(f"/{model_id}")]

    def list_models(self, provider: Optional[str] = None) -> list[ModelMetadata]:
        """List all models, optionally filtered by provider."""
        if provider:
            return [
                m for k, m in self._models.items()
                if k.startswith(f"{provider}/") and not m.deprecated
            ]
        return [m for m in self._models.values() if not m.deprecated]

    def list_provider_models(self, provider: str) -> list[str]:
        """List model IDs for a provider."""
        return self._provider_models.get(provider, [])

    def get_default_model(self, provider: str) -> Optional[str]:
        """Get default model for a provider (first non-deprecated)."""
        models = self.list_provider_models(provider)
        return models[0] if models else None


# Global registry instance
_model_registry: Optional[ModelMetadataRegistry] = None


def get_model_registry() -> ModelMetadataRegistry:
    """Get the global model metadata registry."""
    global _model_registry
    if _model_registry is None:
        _model_registry = ModelMetadataRegistry()
        _populate_default_models(_model_registry)
    return _model_registry


def _populate_default_models(registry: ModelMetadataRegistry) -> None:
    """Populate registry with default model metadata."""
    # OpenAI models
    openai_models = [
        ModelMetadata(
            id="gpt-4o",
            provider="openai",
            display_name="GPT-4o",
            context_window=128000,
            max_output_tokens=16384,
            capabilities=["chat", "streaming", "tools", "vision", "structured_output"],
            pricing_input_per_million=2.50,
            pricing_output_per_million=10.00,
            description="Most capable GPT-4 model with vision",
        ),
        ModelMetadata(
            id="gpt-4o-mini",
            provider="openai",
            display_name="GPT-4o Mini",
            context_window=128000,
            max_output_tokens=16384,
            capabilities=["chat", "streaming", "tools", "vision", "structured_output"],
            pricing_input_per_million=0.15,
            pricing_output_per_million=0.60,
            description="Smaller, faster GPT-4o variant",
        ),
        ModelMetadata(
            id="gpt-4-turbo",
            provider="openai",
            display_name="GPT-4 Turbo",
            context_window=128000,
            max_output_tokens=4096,
            capabilities=["chat", "streaming", "tools", "vision", "structured_output"],
            pricing_input_per_million=10.00,
            pricing_output_per_million=30.00,
            description="Previous generation GPT-4",
        ),
        ModelMetadata(
            id="gpt-3.5-turbo",
            provider="openai",
            display_name="GPT-3.5 Turbo",
            context_window=16384,
            max_output_tokens=4096,
            capabilities=["chat", "streaming", "tools", "structured_output"],
            pricing_input_per_million=0.50,
            pricing_output_per_million=1.50,
            description="Fast, cost-effective model",
        ),
    ]

    # Anthropic models
    anthropic_models = [
        ModelMetadata(
            id="claude-3-5-sonnet-20241022",
            provider="anthropic",
            display_name="Claude 3.5 Sonnet",
            context_window=200000,
            max_output_tokens=8192,
            capabilities=["chat", "streaming", "tools", "vision", "structured_output", "reasoning"],
            pricing_input_per_million=3.00,
            pricing_output_per_million=15.00,
            description="Most capable Claude model",
        ),
        ModelMetadata(
            id="claude-3-5-haiku-20241022",
            provider="anthropic",
            display_name="Claude 3.5 Haiku",
            context_window=200000,
            max_output_tokens=8192,
            capabilities=["chat", "streaming", "tools", "vision", "structured_output"],
            pricing_input_per_million=0.80,
            pricing_output_per_million=4.00,
            description="Fast, cost-effective Claude model",
        ),
        ModelMetadata(
            id="claude-3-opus-20240229",
            provider="anthropic",
            display_name="Claude 3 Opus",
            context_window=200000,
            max_output_tokens=4096,
            capabilities=["chat", "streaming", "tools", "vision", "structured_output"],
            pricing_input_per_million=15.00,
            pricing_output_per_million=75.00,
            description="Previous flagship Claude model",
        ),
    ]

    # Google models
    google_models = [
        ModelMetadata(
            id="gemini-1.5-pro",
            provider="google",
            display_name="Gemini 1.5 Pro",
            context_window=2000000,
            max_output_tokens=8192,
            capabilities=["chat", "streaming", "tools", "vision", "structured_output"],
            pricing_input_per_million=1.25,
            pricing_output_per_million=5.00,
            description="Large context Gemini model",
        ),
        ModelMetadata(
            id="gemini-1.5-flash",
            provider="google",
            display_name="Gemini 1.5 Flash",
            context_window=1000000,
            max_output_tokens=8192,
            capabilities=["chat", "streaming", "tools", "vision", "structured_output"],
            pricing_input_per_million=0.075,
            pricing_output_per_million=0.30,
            description="Fast, efficient Gemini model",
        ),
    ]

    # NVIDIA models
    nvidia_models = [
        ModelMetadata(
            id="meta/llama-3.1-405b-instruct",
            provider="nvidia",
            display_name="Llama 3.1 405B Instruct",
            context_window=131072,
            max_output_tokens=4096,
            capabilities=["chat", "streaming", "tools"],
            description="Largest Llama 3.1 model",
        ),
        ModelMetadata(
            id="meta/llama-3.1-70b-instruct",
            provider="nvidia",
            display_name="Llama 3.1 70B Instruct",
            context_window=131072,
            max_output_tokens=4096,
            capabilities=["chat", "streaming", "tools"],
            description="Mid-size Llama 3.1 model",
        ),
        ModelMetadata(
            id="nvidia/nemotron-3-ultra",
            provider="nvidia",
            display_name="Nemotron 3 Ultra",
            context_window=131072,
            max_output_tokens=4096,
            capabilities=["chat", "streaming"],
            description="NVIDIA's largest Nemotron model",
        ),
    ]

    # OpenRouter models (representative)
    openrouter_models = [
        ModelMetadata(
            id="openai/gpt-4o",
            provider="openrouter",
            display_name="GPT-4o (via OpenRouter)",
            context_window=128000,
            max_output_tokens=16384,
            capabilities=["chat", "streaming", "tools", "vision", "structured_output"],
            description="OpenAI GPT-4o via OpenRouter",
        ),
        ModelMetadata(
            id="anthropic/claude-3.5-sonnet",
            provider="openrouter",
            display_name="Claude 3.5 Sonnet (via OpenRouter)",
            context_window=200000,
            max_output_tokens=8192,
            capabilities=["chat", "streaming", "tools", "vision", "structured_output", "reasoning"],
            description="Anthropic Claude 3.5 Sonnet via OpenRouter",
        ),
        ModelMetadata(
            id="google/gemini-pro-1.5",
            provider="openrouter",
            display_name="Gemini 1.5 Pro (via OpenRouter)",
            context_window=2000000,
            max_output_tokens=8192,
            capabilities=["chat", "streaming", "tools", "vision", "structured_output"],
            description="Google Gemini 1.5 Pro via OpenRouter",
        ),
    ]

    for model in openai_models + anthropic_models + google_models + nvidia_models + openrouter_models:
        registry.register(model)