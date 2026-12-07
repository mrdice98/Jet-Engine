"""JET ENGINE providers package."""

# Import built-in providers to register them
from . import anthropic, google, nvidia, openai, openrouter
from .base import (
    BaseProvider,
    ChatCompletionChunk,
    ChatCompletionRequest,
    ChatCompletionResponse,
    ChatMessage,
    ModelInfo,
    ProviderCapability,
    ToolDefinition,
)
from .health import (
    HealthCheckResult,
    ProviderHealthMonitor,
    ProviderHealthState,
    create_health_monitor,
)
from .models import (
    ModelMetadata,
    ModelMetadataRegistry,
    get_model_registry,
)
from .registry import (
    ProviderRegistry,
    create_provider_from_config,
    discover_providers,
    get_provider,
    get_provider_registry,
    register_provider,
    register_provider_class,
    set_provider_registry,
)
from .router import (
    ProviderRouter,
    RouteDecision,
    RouterConfig,
    RoutingStrategy,
    create_provider_router,
)
from .usage import (
    UsageRecord,
    UsageSummary,
    UsageTracker,
    create_usage_tracker,
)

__all__ = [
    "BaseProvider",
    "ChatCompletionChunk",
    "ChatCompletionRequest",
    "ChatCompletionResponse",
    "ChatMessage",
    "ModelInfo",
    "ProviderCapability",
    "ToolDefinition",
    "ProviderRegistry",
    "get_provider_registry",
    "set_provider_registry",
    "register_provider_class",
    "register_provider",
    "get_provider",
    "create_provider_from_config",
    "discover_providers",
    "ModelMetadata",
    "ModelMetadataRegistry",
    "get_model_registry",
    "ProviderRouter",
    "RouterConfig",
    "RoutingStrategy",
    "RouteDecision",
    "create_provider_router",
    "ProviderHealthMonitor",
    "ProviderHealthState",
    "HealthCheckResult",
    "create_health_monitor",
    "UsageTracker",
    "UsageRecord",
    "UsageSummary",
    "create_usage_tracker",
]
