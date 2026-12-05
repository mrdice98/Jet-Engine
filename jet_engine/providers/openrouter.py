"""JET ENGINE OpenRouter provider implementation."""

from __future__ import annotations

import os
from typing import Any, AsyncIterator, Optional

import httpx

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


class OpenRouterProvider(BaseProvider):
    """OpenRouter API provider for accessing multiple models through a unified API."""

    def __init__(
        self,
        name: str = "openrouter",
        api_key: Optional[str] = None,
        base_url: Optional[str] = None,
        organization: Optional[str] = None,
        timeout: float = 60.0,
        max_retries: int = 3,
        extra_headers: Optional[dict[str, str]] = None,
        extra_params: Optional[dict[str, Any]] = None,
    ):
        if base_url is None:
            base_url = "https://openrouter.ai/api/v1"

        api_key = api_key or os.environ.get("OPENROUTER_API_KEY") or os.environ.get("JET_OPENROUTER_API_KEY")

        super().__init__(
            name=name,
            api_key=api_key,
            base_url=base_url,
            organization=organization,
            timeout=timeout,
            max_retries=max_retries,
            extra_headers=extra_headers,
            extra_params=extra_params,
        )

        self._client: Optional[httpx.AsyncClient] = None
        self._default_models = [
            "openai/gpt-4o",
            "openai/gpt-4o-mini",
            "anthropic/claude-3.5-sonnet",
            "anthropic/claude-3.5-haiku",
            "google/gemini-pro-1.5",
            "google/gemini-flash-1.5",
            "meta-llama/llama-3.1-405b-instruct",
            "meta-llama/llama-3.1-70b-instruct",
            "mistralai/mistral-large",
            "qwen/qwen-2.5-72b-instruct",
        ]

    @property
    def supported_capabilities(self) -> list[ProviderCapability]:
        return [
            ProviderCapability.CHAT_COMPLETION,
            ProviderCapability.STREAMING,
            ProviderCapability.TOOL_CALLING,
            ProviderCapability.VISION,
            ProviderCapability.STRUCTURED_OUTPUT,
            ProviderCapability.REASONING,
            ProviderCapability.MODEL_DISCOVERY,
        ]

    def _get_client(self) -> httpx.AsyncClient:
        """Get or create HTTP client."""
        if self._client is None or self._client.is_closed:
            headers = {
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
                "HTTP-Referer": "https://jet-engine.ai",
                "X-Title": "JET ENGINE",
            }
            if self.extra_headers:
                headers.update(self.extra_headers)

            self._client = httpx.AsyncClient(
                base_url=self.base_url,
                headers=headers,
                timeout=self.timeout,
            )
        return self._client

    def _convert_messages(self, messages: list[ChatMessage]) -> list[dict[str, Any]]:
        """Convert to OpenAI-compatible format (OpenRouter uses OpenAI-compatible API)."""
        result = []
        for msg in messages:
            openai_msg = {"role": msg.role}

            if msg.content is not None:
                openai_msg["content"] = msg.content

            if msg.name:
                openai_msg["name"] = msg.name

            if msg.tool_calls:
                openai_msg["tool_calls"] = msg.tool_calls

            if msg.tool_call_id:
                openai_msg["tool_call_id"] = msg.tool_call_id

            if msg.images:
                content = []
                if msg.content:
                    content.append({"type": "text", "text": msg.content})
                for img in msg.images:
                    if img.get("type") == "image_url":
                        content.append({
                            "type": "image_url",
                            "image_url": img.get("image_url", {}),
                        })
                openai_msg["content"] = content

            result.append(openai_msg)

        return result

    def _convert_tools(self, tools: Optional[list[ToolDefinition]]) -> Optional[list[dict[str, Any]]]:
        """Convert to OpenAI-compatible format."""
        if not tools:
            return None

        return [
            {
                "type": "function",
                "function": {
                    "name": tool.name,
                    "description": tool.description,
                    "parameters": tool.parameters,
                    "strict": tool.strict,
                },
            }
            for tool in tools
        ]

    async def chat_completion(
        self, request: ChatCompletionRequest
    ) -> ChatCompletionResponse:
        """Perform a non-streaming chat completion."""
        errors = self.validate_request(request)
        if errors:
            raise ValueError(f"Request validation failed: {errors}")

        client = self._get_client()

        payload = {
            "model": request.model,
            "messages": self._convert_messages(request.messages),
            "temperature": request.temperature,
            "top_p": request.top_p,
            "stream": False,
        }

        if request.max_tokens:
            payload["max_tokens"] = request.max_tokens
        if request.stop:
            payload["stop"] = request.stop
        if request.presence_penalty != 0:
            payload["presence_penalty"] = request.presence_penalty
        if request.frequency_penalty != 0:
            payload["frequency_penalty"] = request.frequency_penalty
        if request.response_format:
            payload["response_format"] = request.response_format
        if request.tools:
            payload["tools"] = self._convert_tools(request.tools)
        if request.tool_choice:
            payload["tool_choice"] = request.tool_choice

        # OpenRouter specific params
        if "provider" in request.extra_params:
            payload["provider"] = request.extra_params["provider"]
        if "models" in request.extra_params:
            payload["models"] = request.extra_params["models"]
        if "route" in request.extra_params:
            payload["route"] = request.extra_params["route"]

        payload.update(self.extra_params)
        payload.update(request.extra_params)

        response = await client.post("/chat/completions", json=payload)
        response.raise_for_status()
        data = response.json()

        return ChatCompletionResponse(
            id=data.get("id", ""),
            model=data.get("model", request.model),
            choices=data.get("choices", []),
            usage=data.get("usage"),
            metadata={"provider": self.name},
        )

    async def chat_completion_stream(
        self, request: ChatCompletionRequest
    ) -> AsyncIterator[ChatCompletionChunk]:
        """Perform a streaming chat completion."""
        errors = self.validate_request(request)
        if errors:
            raise ValueError(f"Request validation failed: {errors}")

        client = self._get_client()

        payload = {
            "model": request.model,
            "messages": self._convert_messages(request.messages),
            "temperature": request.temperature,
            "top_p": request.top_p,
            "stream": True,
        }

        if request.max_tokens:
            payload["max_tokens"] = request.max_tokens
        if request.stop:
            payload["stop"] = request.stop
        if request.presence_penalty != 0:
            payload["presence_penalty"] = request.presence_penalty
        if request.frequency_penalty != 0:
            payload["frequency_penalty"] = request.frequency_penalty
        if request.response_format:
            payload["response_format"] = request.response_format
        if request.tools:
            payload["tools"] = self._convert_tools(request.tools)
        if request.tool_choice:
            payload["tool_choice"] = request.tool_choice

        # OpenRouter specific params
        if "provider" in request.extra_params:
            payload["provider"] = request.extra_params["provider"]
        if "models" in request.extra_params:
            payload["models"] = request.extra_params["models"]
        if "route" in request.extra_params:
            payload["route"] = request.extra_params["route"]

        payload.update(self.extra_params)
        payload.update(request.extra_params)

        async with client.stream("POST", "/chat/completions", json=payload) as response:
            response.raise_for_status()
            async for line in response.aiter_lines():
                if not line.strip() or line.strip() == "data: [DONE]":
                    continue
                if line.startswith("data: "):
                    line = line[6:]
                try:
                    import json
                    data = json.loads(line)
                    yield ChatCompletionChunk(
                        id=data.get("id", ""),
                        model=data.get("model", request.model),
                        choices=data.get("choices", []),
                        usage=data.get("usage"),
                    )
                except json.JSONDecodeError:
                    continue

    async def list_models(self) -> list[ModelInfo]:
        """List available models from OpenRouter."""
        if self._models_loaded and self._models:
            return list(self._models.values())

        client = self._get_client()

        try:
            response = await client.get("/models")
            response.raise_for_status()
            data = response.json()

            models = []
            for model_data in data.get("data", []):
                model_id = model_data.get("id", "")
                if not model_id:
                    continue

                # Parse capabilities from OpenRouter model data
                capabilities = self._parse_openrouter_capabilities(model_data)

                model = ModelInfo(
                    id=model_id,
                    name=model_data.get("name", model_id),
                    provider=self.name,
                    capabilities=capabilities,
                    context_window=model_data.get("context_length", 4096),
                    max_output_tokens=self._get_max_output_tokens(model_id),
                    pricing_input_per_million=model_data.get("pricing", {}).get("prompt"),
                    pricing_output_per_million=model_data.get("pricing", {}).get("completion"),
                    metadata={
                        "description": model_data.get("description", ""),
                        "architecture": model_data.get("architecture", {}),
                        "top_provider": model_data.get("top_provider", {}),
                    },
                )
                models.append(model)
                self._models[model_id] = model

            self._models_loaded = True
            return models

        except Exception:
            return self._get_default_models()

    def _parse_openrouter_capabilities(self, model_data: dict[str, Any]) -> list[ProviderCapability]:
        """Parse capabilities from OpenRouter model data."""
        capabilities = [
            ProviderCapability.CHAT_COMPLETION,
            ProviderCapability.STREAMING,
        ]

        model_id = model_data.get("id", "").lower()
        architecture = model_data.get("architecture", {})
        modality = architecture.get("modality", "")

        if "tool" in modality or "function" in modality:
            capabilities.append(ProviderCapability.TOOL_CALLING)

        if "image" in modality or "vision" in modality:
            capabilities.append(ProviderCapability.VISION)

        if "structured" in modality or "json" in modality:
            capabilities.append(ProviderCapability.STRUCTURED_OUTPUT)

        # Check for reasoning models
        if any(x in model_id for x in ["o1", "o3", "reasoning", "r1"]):
            capabilities.append(ProviderCapability.REASONING)

        return capabilities

    def _get_max_output_tokens(self, model_id: str) -> int:
        """Get max output tokens for model."""
        model_lower = model_id.lower()
        if "gpt-4o" in model_lower:
            return 16384
        elif "claude-3.5" in model_lower:
            return 8192
        elif "llama-3.1-405b" in model_lower:
            return 8192
        elif "gemini" in model_lower:
            return 8192
        return 4096

    def _get_default_models(self) -> list[ModelInfo]:
        """Get default model list."""
        models = []
        for model_id in self._default_models:
            model = ModelInfo(
                id=model_id,
                name=model_id.split("/")[-1],
                provider=self.name,
                capabilities=self._parse_openrouter_capabilities({"id": model_id, "architecture": {}}),
                context_window=128000 if "gpt-4o" in model_id else 200000,
                max_output_tokens=self._get_max_output_tokens(model_id),
            )
            models.append(model)
            self._models[model_id] = model
        self._models_loaded = True
        return models

    async def close(self) -> None:
        """Close HTTP client."""
        if self._client and not self._client.is_closed:
            await self._client.aclose()
            self._client = None

    async def __aenter__(self) -> OpenRouterProvider:
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb) -> None:
        await self.close()