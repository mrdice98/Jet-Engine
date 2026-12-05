"""JET ENGINE providers package."""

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

from .registry import (
    ProviderRegistry,
    get_provider_registry,
    set_provider_registry,
    register_provider_class,
    register_provider,
    get_provider,
    create_provider_from_config,
    discover_providers,
)

from .models import (
    ModelMetadata,
    ModelMetadataRegistry,
    get_model_registry,
)

from .router import (
    ProviderRouter,
    RouterConfig,
    RoutingStrategy,
    RouteDecision,
    create_provider_router,
)

from .health import (
    ProviderHealthMonitor,
    ProviderHealthState,
    HealthCheckResult,
    create_health_monitor,
)

from .usage import (
    UsageTracker,
    UsageRecord,
    UsageSummary,
    create_usage_tracker,
)

# Import built-in providers to register them
from . import openai
from . import anthropic
from . import google
from . import nvidia
from . import openrouter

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