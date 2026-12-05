"""JET ENGINE OpenAI provider implementation."""

from __future__ import annotations

import json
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


class OpenAIProvider(BaseProvider):
    """OpenAI and OpenAI-compatible API provider."""

    def __init__(
        self,
        name: str = "openai",
        api_key: Optional[str] = None,
        base_url: Optional[str] = None,
        organization: Optional[str] = None,
        timeout: float = 60.0,
        max_retries: int = 3,
        extra_headers: Optional[dict[str, str]] = None,
        extra_params: Optional[dict[str, Any]] = None,
    ):
        # Default to OpenAI API if not specified
        if base_url is None:
            base_url = "https://api.openai.com/v1"

        api_key = api_key or os.environ.get("OPENAI_API_KEY") or os.environ.get("JET_OPENAI_API_KEY")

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
            "gpt-4o",
            "gpt-4o-mini",
            "gpt-4-turbo",
            "gpt-4",
            "gpt-3.5-turbo",
        ]

    @property
    def supported_capabilities(self) -> list[ProviderCapability]:
        return [
            ProviderCapability.CHAT_COMPLETION,
            ProviderCapability.STREAMING,
            ProviderCapability.TOOL_CALLING,
            ProviderCapability.VISION,
            ProviderCapability.STRUCTURED_OUTPUT,
            ProviderCapability.MODEL_DISCOVERY,
            ProviderCapability.EMBEDDINGS,
        ]

    def _get_client(self) -> httpx.AsyncClient:
        """Get or create HTTP client."""
        if self._client is None or self._client.is_closed:
            headers = {
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
            }
            if self.organization:
                headers["OpenAI-Organization"] = self.organization
            if self.extra_headers:
                headers.update(self.extra_headers)

            self._client = httpx.AsyncClient(
                base_url=self.base_url,
                headers=headers,
                timeout=self.timeout,
            )
        return self._client

    def _convert_messages(self, messages: list[ChatMessage]) -> list[dict[str, Any]]:
        """Convert internal message format to OpenAI format."""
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
                # Convert to OpenAI vision format
                content = []
                if msg.content:
                    content.append({"type": "text", "text": msg.content})
                for img in msg.images:
                    if img.get("type") == "image_url":
                        content.append(
                            {
                                "type": "image_url",
                                "image_url": img.get("image_url", {}),
                            }
                        )
                    elif img.get("type") == "base64":
                        content.append(
                            {
                                "type": "image_url",
                                "image_url": {
                                    "url": f"data:{img.get('mime_type', 'image/png')};base64,{img.get('data')}"
                                },
                            }
                        )
                openai_msg["content"] = content

            result.append(openai_msg)

        return result

    def _convert_tools(self, tools: Optional[list[ToolDefinition]]) -> Optional[list[dict[str, Any]]]:
        """Convert internal tool format to OpenAI format."""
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
        # Validate request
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

        # Add extra params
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
        """List available models from the provider."""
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
                model = ModelInfo(
                    id=model_id,
                    name=model_id,
                    provider=self.name,
                    capabilities=self._infer_capabilities(model_id),
                    context_window=self._get_context_window(model_id),
                    max_output_tokens=self._get_max_output_tokens(model_id),
                )
                models.append(model)
                self._models[model_id] = model

            self._models_loaded = True
            return models

        except Exception:
            # Fallback to default models
            return self._get_default_models()

    def _infer_capabilities(self, model_id: str) -> list[ProviderCapability]:
        """Infer model capabilities from model ID."""
        capabilities = [
            ProviderCapability.CHAT_COMPLETION,
            ProviderCapability.STREAMING,
        ]

        model_lower = model_id.lower()
        if any(x in model_lower for x in ["gpt-4", "gpt-3.5", "o1", "o3"]):
            capabilities.extend([
                ProviderCapability.TOOL_CALLING,
                ProviderCapability.STRUCTURED_OUTPUT,
            ])

        if any(x in model_lower for x in ["gpt-4o", "gpt-4-turbo", "gpt-4-vision"]):
            capabilities.append(ProviderCapability.VISION)

        if any(x in model_lower for x in ["o1", "o3"]):
            capabilities.append(ProviderCapability.REASONING)

        return capabilities

    def _get_context_window(self, model_id: str) -> int:
        """Get context window for model."""
        model_lower = model_id.lower()
        if "gpt-4o" in model_lower or "gpt-4-turbo" in model_lower:
            return 128000
        elif "gpt-4" in model_lower:
            return 8192
        elif "gpt-3.5" in model_lower:
            return 16384
        elif "o1" in model_lower:
            return 200000
        return 4096

    def _get_max_output_tokens(self, model_id: str) -> int:
        """Get max output tokens for model."""
        model_lower = model_id.lower()
        if "gpt-4o" in model_lower:
            return 16384
        elif "o1" in model_lower:
            return 100000
        return 4096

    def _get_default_models(self) -> list[ModelInfo]:
        """Get default model list when API discovery fails."""
        models = []
        for model_id in self._default_models:
            model = ModelInfo(
                id=model_id,
                name=model_id,
                provider=self.name,
                capabilities=self._infer_capabilities(model_id),
                context_window=self._get_context_window(model_id),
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

    async def __aenter__(self) -> OpenAIProvider:
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb) -> None:
        await self.close()