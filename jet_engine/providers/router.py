"""Provider Router - Intelligent routing to best available provider."""

from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any, Optional

from .base import BaseProvider, ChatCompletionRequest, ChatCompletionResponse, ModelInfo, ProviderCapability, ProviderRegistry
from ..telemetry import trace_event, trace_span


class RoutingStrategy(Enum):
    """Strategy for routing requests."""
    COST_OPTIMIZED = "cost_optimized"
    LATENCY_OPTIMIZED = "latency_optimized"
    QUALITY_OPTIMIZED = "quality_optimized"
    BALANCED = "balanced"
    PRIORITY_ORDER = "priority_order"


@dataclass
class RouteDecision:
    """Decision made by the router."""
    provider: BaseProvider
    model: str
    strategy: RoutingStrategy
    reason: str
    alternatives: list[tuple[BaseProvider, str, str]]  # (provider, model, reason)
    timestamp: datetime = field(default_factory=datetime.now)


@dataclass
class RouterConfig:
    """Configuration for provider router."""
    strategy: RoutingStrategy = RoutingStrategy.BALANCED
    provider_priority: list[str] = field(default_factory=list)  # Ordered list of provider names
    fallback_enabled: bool = True
    max_fallback_attempts: int = 3
    health_check_interval_seconds: int = 60
    cost_weight: float = 0.3
    latency_weight: float = 0.4
    quality_weight: float = 0.3
    enable_model_discovery: bool = True


class ProviderRouter:
    """Routes requests to the best available provider based on strategy."""
    
    def __init__(
        self,
        registry: ProviderRegistry,
        config: Optional[RouterConfig] = None,
    ):
        self.registry = registry
        self.config = config or RouterConfig()
        self._health_monitor = None  # Set by ProviderHealthMonitor
        self._usage_tracker = None  # Set by UsageTracker
        self._model_cache: dict[str, list[ModelInfo]] = {}
        self._model_cache_time: dict[str, float] = {}
        self._cache_ttl = 300  # 5 minutes
    
    def set_health_monitor(self, health_monitor) -> None:
        self._health_monitor = health_monitor
    
    def set_usage_tracker(self, usage_tracker) -> None:
        self._usage_tracker = usage_tracker
    
    async def route(
        self,
        request: ChatCompletionRequest,
        preferred_provider: Optional[str] = None,
        preferred_model: Optional[str] = None,
    ) -> RouteDecision:
        """Route a request to the best provider."""
        with trace_span("provider_route"):
            # If specific provider/model requested, use it
            if preferred_provider and preferred_model:
                provider = self.registry.get_provider(preferred_provider)
                if provider:
                    model = await self._get_model(provider, preferred_model)
                    if model:
                        return RouteDecision(
                            provider=provider,
                            model=preferred_model,
                            strategy=self.config.strategy,
                            reason="Explicit provider/model requested",
                            alternatives=[],
                        )
            
            # Get available providers
            available = await self._get_available_providers()
            
            if not available:
                raise ValueError("No available providers")
            
            # Apply routing strategy
            decision = await self._apply_strategy(available, request, preferred_model)
            
            trace_event("provider_routed",
                       provider=decision.provider.name,
                       model=decision.model,
                       strategy=decision.strategy.value,
                       reason=decision.reason)
            
            return decision
    
    async def _get_available_providers(self) -> list[BaseProvider]:
        """Get list of healthy providers."""
        providers = []
        for name in self.registry.list_providers():
            provider = self.registry.get_provider(name)
            if provider and await self._is_provider_healthy(provider):
                providers.append(provider)
        return providers
    
    async def _is_provider_healthy(self, provider: BaseProvider) -> bool:
        """Check if provider is healthy."""
        if self._health_monitor:
            return await self._health_monitor.is_healthy(provider.name)
        return True  # Default to healthy if no monitor
    
    async def _apply_strategy(
        self,
        providers: list[BaseProvider],
        request: ChatCompletionRequest,
        preferred_model: Optional[str] = None,
    ) -> RouteDecision:
        """Apply routing strategy to select provider."""
        
        if self.config.strategy == RoutingStrategy.PRIORITY_ORDER:
            return await self._route_priority_order(providers, request, preferred_model)
        elif self.config.strategy == RoutingStrategy.COST_OPTIMIZED:
            return await self._route_cost_optimized(providers, request, preferred_model)
        elif self.config.strategy == RoutingStrategy.LATENCY_OPTIMIZED:
            return await self._route_latency_optimized(providers, request, preferred_model)
        elif self.config.strategy == RoutingStrategy.QUALITY_OPTIMIZED:
            return await self._route_quality_optimized(providers, request, preferred_model)
        else:  # BALANCED
            return await self._route_balanced(providers, request, preferred_model)
    
    async def _route_priority_order(
        self,
        providers: list[BaseProvider],
        request: ChatCompletionRequest,
        preferred_model: Optional[str] = None,
    ) -> RouteDecision:
        """Route based on configured priority order."""
        # Map provider names to instances
        provider_map = {p.name: p for p in providers}
        
        for provider_name in self.config.provider_priority:
            if provider_name in provider_map:
                provider = provider_map[provider_name]
                model = await self._select_model(provider, request, preferred_model)
                if model:
                    alternatives = []
                    for p in providers:
                        if p != provider:
                            alt_model = await self._select_model(p, request, preferred_model)
                            if alt_model:
                                alternatives.append((p, alt_model, "Alternative provider"))
                    
                    return RouteDecision(
                        provider=provider,
                        model=model,
                        strategy=RoutingStrategy.PRIORITY_ORDER,
                        reason=f"Priority provider: {provider_name}",
                        alternatives=alternatives,
                    )
        
        # Fallback to first available
        provider = providers[0]
        model = await self._select_model(provider, request, preferred_model)
        return RouteDecision(
            provider=provider,
            model=model,
            strategy=RoutingStrategy.PRIORITY_ORDER,
            reason="Fallback to first available",
            alternatives=[],
        )
    
    async def _route_cost_optimized(
        self,
        providers: list[BaseProvider],
        request: ChatCompletionRequest,
        preferred_model: Optional[str] = None,
    ) -> RouteDecision:
        """Route to cheapest capable provider."""
        best_provider = None
        best_model = None
        best_cost = float('inf')
        alternatives = []
        
        for provider in providers:
            model = await self._select_model(provider, request, preferred_model)
            if not model:
                continue
            
            model_info = await provider.get_model(model)
            if model_info and model_info.pricing_input_per_million:
                # Estimate cost for this request
                input_tokens = sum(len(m.content or "") for m in request.messages) // 4
                cost = (input_tokens / 1_000_000) * model_info.pricing_input_per_million
                
                if cost < best_cost:
                    if best_provider:
                        alternatives.append((best_provider, best_model, f"Cost: ${best_cost:.6f}"))
                    best_provider = provider
                    best_model = model
                    best_cost = cost
                else:
                    alternatives.append((provider, model, f"Cost: ${cost:.6f}"))
        
        if best_provider:
            return RouteDecision(
                provider=best_provider,
                model=best_model,
                strategy=RoutingStrategy.COST_OPTIMIZED,
                reason=f"Lowest cost: ${best_cost:.6f}",
                alternatives=alternatives,
            )
        
        # Fallback
        provider = providers[0]
        model = await self._select_model(provider, request, preferred_model)
        return RouteDecision(
            provider=provider,
            model=model,
            strategy=RoutingStrategy.COST_OPTIMIZED,
            reason="Fallback (no pricing info)",
            alternatives=[],
        )
    
    async def _route_latency_optimized(
        self,
        providers: list[BaseProvider],
        request: ChatCompletionRequest,
        preferred_model: Optional[str] = None,
    ) -> RouteDecision:
        """Route to lowest latency provider."""
        if self._health_monitor:
            # Use health monitor's latency data
            best_provider = None
            best_latency = float('inf')
            best_model = None
            alternatives = []
            
            for provider in providers:
                model = await self._select_model(provider, request, preferred_model)
                if not model:
                    continue
                
                latency = await self._health_monitor.get_avg_latency(provider.name)
                if latency is not None and latency < best_latency:
                    if best_provider:
                        alternatives.append((best_provider, best_model, f"Latency: {best_latency:.0f}ms"))
                    best_provider = provider
                    best_model = model
                    best_latency = latency
                elif latency is not None:
                    alternatives.append((provider, model, f"Latency: {latency:.0f}ms"))
            
            if best_provider:
                return RouteDecision(
                    provider=best_provider,
                    model=best_model,
                    strategy=RoutingStrategy.LATENCY_OPTIMIZED,
                    reason=f"Lowest latency: {best_latency:.0f}ms",
                    alternatives=alternatives,
                )
        
        # Fallback to first available
        provider = providers[0]
        model = await self._select_model(provider, request, preferred_model)
        return RouteDecision(
            provider=provider,
            model=model,
            strategy=RoutingStrategy.LATENCY_OPTIMIZED,
            reason="Fallback (no latency data)",
            alternatives=[],
        )
    
    async def _route_quality_optimized(
        self,
        providers: list[BaseProvider],
        request: ChatCompletionRequest,
        preferred_model: Optional[str] = None,
    ) -> RouteDecision:
        """Route to highest quality provider (based on model capabilities)."""
        # Prefer models with more capabilities
        best_provider = None
        best_model = None
        best_score = -1
        alternatives = []
        
        for provider in providers:
            model = await self._select_model(provider, request, preferred_model)
            if not model:
                continue
            
            model_info = await provider.get_model(model)
            if model_info:
                # Score based on capabilities
                score = len(model_info.capabilities)
                if model_info.supports_reasoning:
                    score += 10
                if model_info.supports_tools:
                    score += 5
                if model_info.context_window > 32000:
                    score += 5
                
                if score > best_score:
                    if best_provider:
                        alternatives.append((best_provider, best_model, f"Score: {best_score}"))
                    best_provider = provider
                    best_model = model
                    best_score = score
                else:
                    alternatives.append((provider, model, f"Score: {score}"))
        
        if best_provider:
            return RouteDecision(
                provider=best_provider,
                model=best_model,
                strategy=RoutingStrategy.QUALITY_OPTIMIZED,
                reason=f"Highest capability score: {best_score}",
                alternatives=alternatives,
            )
        
        provider = providers[0]
        model = await self._select_model(provider, request, preferred_model)
        return RouteDecision(
            provider=provider,
            model=model,
            strategy=RoutingStrategy.QUALITY_OPTIMIZED,
            reason="Fallback",
            alternatives=[],
        )
    
    async def _route_balanced(
        self,
        providers: list[BaseProvider],
        request: ChatCompletionRequest,
        preferred_model: Optional[str] = None,
    ) -> RouteDecision:
        """Route using balanced scoring."""
        best_provider = None
        best_model = None
        best_score = -1
        alternatives = []
        
        for provider in providers:
            model = await self._select_model(provider, request, preferred_model)
            if not model:
                continue
            
            model_info = await provider.get_model(model)
            score = 0
            
            if model_info:
                # Cost score (lower is better)
                if model_info.pricing_input_per_million:
                    cost_score = max(0, 100 - (model_info.pricing_input_per_million * 10))
                    score += cost_score * self.config.cost_weight
                
                # Latency score (from health monitor)
                if self._health_monitor:
                    latency = await self._health_monitor.get_avg_latency(provider.name)
                    if latency is not None:
                        latency_score = max(0, 100 - latency / 10)
                        score += latency_score * self.config.latency_weight
                
                # Quality score
                quality_score = len(model_info.capabilities) * 5
                if model_info.supports_reasoning:
                    quality_score += 20
                if model_info.supports_tools:
                    quality_score += 10
                score += quality_score * self.config.quality_weight
            
            if score > best_score:
                if best_provider:
                    alternatives.append((best_provider, best_model, f"Score: {best_score:.1f}"))
                best_provider = provider
                best_model = model
                best_score = score
            else:
                alternatives.append((provider, model, f"Score: {score:.1f}"))
        
        if best_provider:
            return RouteDecision(
                provider=best_provider,
                model=best_model,
                strategy=RoutingStrategy.BALANCED,
                reason=f"Best balanced score: {best_score:.1f}",
                alternatives=alternatives,
            )
        
        provider = providers[0]
        model = await self._select_model(provider, request, preferred_model)
        return RouteDecision(
            provider=provider,
            model=model,
            strategy=RoutingStrategy.BALANCED,
            reason="Fallback",
            alternatives=[],
        )
    
    async def _select_model(
        self,
        provider: BaseProvider,
        request: ChatCompletionRequest,
        preferred_model: Optional[str] = None,
    ) -> Optional[str]:
        """Select best model for provider."""
        if preferred_model:
            model = await provider.get_model(preferred_model)
            if model:
                return preferred_model
        
        # Use model from request
        if request.model:
            model = await provider.get_model(request.model)
            if model:
                return request.model
        
        # Discover models if enabled
        if self.config.enable_model_discovery:
            models = await self._get_models(provider)
            if models:
                # Prefer models with tool calling if tools requested
                if request.tools:
                    for m in models:
                        if m.supports_tools:
                            return m.id
                # Return first available
                return models[0].id
        
        return None
    
    async def _get_models(self, provider: BaseProvider) -> list[ModelInfo]:
        """Get models with caching."""
        cache_key = provider.name
        now = time.time()
        
        if cache_key in self._model_cache:
            if now - self._model_cache_time[cache_key] < self._cache_ttl:
                return self._model_cache[cache_key]
        
        try:
            models = await provider.list_models()
            self._model_cache[cache_key] = models
            self._model_cache_time[cache_key] = now
            return models
        except Exception:
            return []
    
    async def _get_model(self, provider: BaseProvider, model_id: str) -> Optional[ModelInfo]:
        """Get specific model."""
        return await provider.get_model(model_id)
    
    async def execute_with_fallback(
        self,
        request: ChatCompletionRequest,
        preferred_provider: Optional[str] = None,
        preferred_model: Optional[str] = None,
    ) -> ChatCompletionResponse:
        """Execute request with automatic fallback."""
        if not self.config.fallback_enabled:
            decision = await self.route(request, preferred_provider, preferred_model)
            return await decision.provider.chat_completion(request)
        
        attempted = []
        max_attempts = self.config.max_fallback_attempts
        
        for attempt in range(max_attempts):
            try:
                decision = await self.route(request, preferred_provider, preferred_model)
                
                if decision.provider.name in attempted:
                    # Try alternatives
                    for alt_provider, alt_model, _ in decision.alternatives:
                        if alt_provider.name not in attempted:
                            decision = RouteDecision(
                                provider=alt_provider,
                                model=alt_model,
                                strategy=decision.strategy,
                                reason=f"Fallback from {decision.provider.name}",
                                alternatives=[],
                            )
                            break
                    else:
                        raise ValueError("All providers attempted")
                
                attempted.append(decision.provider.name)
                
                response = await decision.provider.chat_completion(request)
                
                # Record usage
                if self._usage_tracker and response.usage:
                    await self._usage_tracker.record_usage(
                        provider=decision.provider.name,
                        model=decision.model,
                        usage=response.usage,
                    )
                
                return response
                
            except Exception as e:
                trace_event("provider_fallback_attempt",
                           attempt=attempt + 1,
                           provider=decision.provider.name if 'decision' in dir() else 'unknown',
                           error=str(e))
                
                if self._health_monitor:
                    await self._health_monitor.record_error(decision.provider.name)
                
                if attempt == max_attempts - 1:
                    raise
        
        raise ValueError("Max fallback attempts reached")
    
    async def execute_stream_with_fallback(
        self,
        request: ChatCompletionRequest,
        preferred_provider: Optional[str] = None,
        preferred_model: Optional[str] = None,
    ):
        """Execute streaming request with fallback."""
        # For streaming, we don't fallback mid-stream
        decision = await self.route(request, preferred_provider, preferred_model)
        
        async for chunk in decision.provider.chat_completion_stream(request):
            yield chunk
        
        # Record usage if available in final chunk
        if self._usage_tracker and hasattr(chunk, 'usage') and chunk.usage:
            await self._usage_tracker.record_usage(
                provider=decision.provider.name,
                model=decision.model,
                usage=chunk.usage,
            )
    
    def get_routing_stats(self) -> dict[str, Any]:
        """Get routing statistics."""
        return {
            "strategy": self.config.strategy.value,
            "providers_available": len(self.registry.list_providers()),
            "fallback_enabled": self.config.fallback_enabled,
            "max_fallback_attempts": self.config.max_fallback_attempts,
        }


async def create_provider_router(
    registry: ProviderRegistry,
    config: Optional[RouterConfig] = None,
) -> ProviderRouter:
    """Factory function to create a provider router."""
    return ProviderRouter(registry, config)