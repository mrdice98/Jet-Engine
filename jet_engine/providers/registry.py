"""JET ENGINE provider registry.

Manages provider registration, discovery, and instantiation.
"""

from __future__ import annotations

from typing import Any, Optional

from .base import (
    BaseProvider,
    ModelInfo,
    ProviderCapability,
    ProviderRegistry,
    get_provider_registry,
    set_provider_registry,
)


__all__ = [
    "BaseProvider",
    "ModelInfo",
    "ProviderCapability",
    "ProviderRegistry",
    "get_provider_registry",
    "set_provider_registry",
    "register_provider_class",
    "register_provider",
    "get_provider",
    "create_provider_from_config",
    "discover_providers",
]


def register_provider_class(name: str, provider_class: type[BaseProvider]) -> None:
    """Register a provider class globally."""
    registry = get_provider_registry()
    registry.register_provider_class(name, provider_class)


def register_provider(provider: BaseProvider) -> None:
    """Register a provider instance globally."""
    registry = get_provider_registry()
    registry.register_provider(provider)


def get_provider(name: str) -> Optional[BaseProvider]:
    """Get a provider by name from the global registry."""
    registry = get_provider_registry()
    return registry.get_provider(name)


async def create_provider_from_config(
    name: str, config: dict[str, Any]
) -> BaseProvider:
    """Create and register a provider from configuration."""
    registry = get_provider_registry()
    return registry.get_or_create_provider(name, config)


def discover_providers() -> list[str]:
    """Discover all available provider classes."""
    registry = get_provider_registry()
    return registry.list_available_provider_classes()


# Import and register built-in providers
def _register_builtin_providers() -> None:
    """Register all built-in provider classes."""
    try:
        from .openai import OpenAIProvider

        register_provider_class("openai", OpenAIProvider)
    except ImportError:
        pass

    try:
        from .anthropic import AnthropicProvider

        register_provider_class("anthropic", AnthropicProvider)
    except ImportError:
        pass

    try:
        from .google import GoogleProvider

        register_provider_class("google", GoogleProvider)
    except ImportError:
        pass

    try:
        from .nvidia import NVIDIAProvider

        register_provider_class("nvidia", NVIDIAProvider)
    except ImportError:
        pass

    try:
        from .openrouter import OpenRouterProvider

        register_provider_class("openrouter", OpenRouterProvider)
    except ImportError:
        pass


# Auto-register on module import
_register_builtin_providers()