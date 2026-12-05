"""JET ENGINE Google Gemini provider implementation."""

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


class GoogleProvider(BaseProvider):
    """Google Gemini API provider."""

    def __init__(
        self,
        name: str = "google",
        api_key: Optional[str] = None,
        base_url: Optional[str] = None,
        organization: Optional[str] = None,
        timeout: float = 60.0,
        max_retries: int = 3,
        extra_headers: Optional[dict[str, str]] = None,
        extra_params: Optional[dict[str, Any]] = None,
    ):
        if base_url is None:
            base_url = "https://generativelanguage.googleapis.com/v1beta"

        api_key = api_key or os.environ.get("GOOGLE_API_KEY") or os.environ.get("JET_GOOGLE_API_KEY") or os.environ.get("GEMINI_API_KEY")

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
            "gemini-1.5-pro",
            "gemini-1.5-flash",
            "gemini-1.0-pro",
        ]

    @property
    def supported_capabilities(self) -> list[ProviderCapability]:
        return [
            ProviderCapability.CHAT_COMPLETION,
            ProviderCapability.STREAMING,
            ProviderCapability.TOOL_CALLING,
            ProviderCapability.VISION,
            ProviderCapability.STRUCTURED_OUTPUT,
        ]

    def _get_client(self) -> httpx.AsyncClient:
        """Get or create HTTP client."""
        if self._client is None or self._client.is_closed:
            headers = {
                "Content-Type": "application/json",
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
        """Convert internal message format to Gemini format."""
        result = []
        for msg in messages:
            role = "model" if msg.role == "assistant" else "user"
            if msg.role == "system":
                role = "user"  # Gemini doesn't have system role, prepend to first user message

            parts = []
            if msg.content:
                parts.append({"text": msg.content})

            if msg.images:
                for img in msg.images:
                    if img.get("type") == "image_url":
                        url = img.get("image_url", {}).get("url", "")
                        if url.startswith("data:"):
                            header, data = url.split(",", 1)
                            mime_type = header.split(";")[0].split(":")[1]
                            parts.append({
                                "inline_data": {
                                    "mime_type": mime_type,
                                    "data": data,
                                },
                            })
                    elif img.get("type") == "base64":
                        parts.append({
                            "inline_data": {
                                "mime_type": img.get("mime_type", "image/png"),
                                "data": img.get("data", ""),
                            },
                        })

            if msg.tool_calls:
                for tc in msg.tool_calls:
                    if tc.get("type") == "function":
                        func = tc.get("function", {})
                        parts.append({
                            "function_call": {
                                "name": func.get("name", ""),
                                "args": func.get("arguments", {}),
                            },
                        })

            if msg.tool_call_id:
                # Tool result
                parts.append({
                    "function_response": {
                        "name": msg.name or "",
                        "response": {"result": msg.content or ""},
                    },
                })

            result.append({
                "role": role,
                "parts": parts,
            })

        return result

    def _convert_tools(self, tools: Optional[list[ToolDefinition]]) -> Optional[list[dict[str, Any]]]:
        """Convert internal tool format to Gemini format."""
        if not tools:
            return None

        return [
            {
                "function_declarations": [
                    {
                        "name": tool.name,
                        "description": tool.description,
                        "parameters": tool.parameters,
                    }
                    for tool in tools
                ],
            }
        ]

    def _build_url(self, endpoint: str, stream: bool = False) -> str:
        """Build the full URL with API key."""
        method = "streamGenerateContent" if stream else "generateContent"
        return f"{endpoint}/models/{self._current_model}:{method}?key={self.api_key}"

    async def chat_completion(
        self, request: ChatCompletionRequest
    ) -> ChatCompletionResponse:
        """Perform a non-streaming chat completion."""
        errors = self.validate_request(request)
        if errors:
            raise ValueError(f"Request validation failed: {errors}")

        client = self._get_client()
        self._current_model = request.model

        messages = self._convert_messages(request.messages)

        payload = {
            "contents": messages,
            "generationConfig": {
                "temperature": request.temperature,
                "topP": request.top_p,
                "maxOutputTokens": request.max_tokens or 8192,
                "stopSequences": request.stop or [],
            },
        }

        if request.tools:
            payload["tools"] = self._convert_tools(request.tools)

        if request.response_format:
            payload["generationConfig"]["responseMimeType"] = "application/json"
            payload["generationConfig"]["responseSchema"] = request.response_format

        payload.update(self.extra_params)
        payload.update(request.extra_params)

        url = self._build_url(self.base_url, stream=False)
        response = await client.post(url, json=payload)
        response.raise_for_status()
        data = response.json()

        # Convert response
        choices = []
        candidates = data.get("candidates", [])
        for idx, candidate in enumerate(candidates):
            content = candidate.get("content", {})
            parts = content.get("parts", [])

            choice = {"index": idx, "message": {"role": "assistant", "content": ""}}

            for part in parts:
                if "text" in part:
                    choice["message"]["content"] += part["text"]
                elif "functionCall" in part:
                    fc = part["functionCall"]
                    if "tool_calls" not in choice["message"]:
                        choice["message"]["tool_calls"] = []
                    choice["message"]["tool_calls"].append({
                        "id": f"call_{idx}",
                        "type": "function",
                        "function": {
                            "name": fc.get("name", ""),
                            "arguments": json.dumps(fc.get("args", {})),
                        },
                    })

            finish_reason = candidate.get("finishReason", "STOP")
            choice["finish_reason"] = finish_reason.lower() if finish_reason != "STOP" else "stop"
            choices.append(choice)

        usage = data.get("usageMetadata", {})
        return ChatCompletionResponse(
            id=data.get("name", "").split("/")[-1] if data.get("name") else "",
            model=request.model,
            choices=choices,
            usage={
                "prompt_tokens": usage.get("promptTokenCount", 0),
                "completion_tokens": usage.get("candidatesTokenCount", 0),
                "total_tokens": usage.get("totalTokenCount", 0),
            } if usage else None,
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
        self._current_model = request.model

        messages = self._convert_messages(request.messages)

        payload = {
            "contents": messages,
            "generationConfig": {
                "temperature": request.temperature,
                "topP": request.top_p,
                "maxOutputTokens": request.max_tokens or 8192,
                "stopSequences": request.stop or [],
            },
        }

        if request.tools:
            payload["tools"] = self._convert_tools(request.tools)

        payload.update(self.extra_params)
        payload.update(request.extra_params)

        url = self._build_url(self.base_url, stream=True)
        async with client.stream("POST", url, json=payload) as response:
            response.raise_for_status()
            async for line in response.aiter_lines():
                if not line.strip():
                    continue
                try:
                    data = json.loads(line)

                    candidates = data.get("candidates", [])
                    for candidate in candidates:
                        content = candidate.get("content", {})
                        parts = content.get("parts", [])

                        choices = []
                        for part in parts:
                            if "text" in part:
                                choices.append({
                                    "index": 0,
                                    "delta": {"content": part["text"]},
                                })
                            elif "functionCall" in part:
                                fc = part["functionCall"]
                                choices.append({
                                    "index": 0,
                                    "delta": {
                                        "tool_calls": [{
                                            "id": f"call_{len(choices)}",
                                            "type": "function",
                                            "function": {
                                                "name": fc.get("name", ""),
                                                "arguments": json.dumps(fc.get("args", {})),
                                            },
                                        }],
                                    },
                                })

                        if choices:
                            usage = data.get("usageMetadata")
                            yield ChatCompletionChunk(
                                id=data.get("name", "").split("/")[-1] if data.get("name") else "",
                                model=request.model,
                                choices=choices,
                                usage={
                                    "prompt_tokens": usage.get("promptTokenCount", 0),
                                    "completion_tokens": usage.get("candidatesTokenCount", 0),
                                    "total_tokens": usage.get("totalTokenCount", 0),
                                } if usage else None,
                            )
                except json.JSONDecodeError:
                    continue

    async def list_models(self) -> list[ModelInfo]:
        """List available models from the provider."""
        if self._models_loaded and self._models:
            return list(self._models.values())

        client = self._get_client()

        try:
            response = await client.get(f"{self.base_url}/models?key={self.api_key}")
            response.raise_for_status()
            data = response.json()

            models = []
            for model_data in data.get("models", []):
                model_id = model_data.get("name", "").replace("models/", "")
                if not model_id:
                    continue

                model = ModelInfo(
                    id=model_id,
                    name=model_data.get("displayName", model_id),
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
            return self._get_default_models()

    def _infer_capabilities(self, model_id: str) -> list[ProviderCapability]:
        """Infer model capabilities from model ID."""
        capabilities = [
            ProviderCapability.CHAT_COMPLETION,
            ProviderCapability.STREAMING,
        ]

        model_lower = model_id.lower()
        if "1.5" in model_lower or "pro" in model_lower:
            capabilities.extend([
                ProviderCapability.TOOL_CALLING,
                ProviderCapability.VISION,
                ProviderCapability.STRUCTURED_OUTPUT,
            ])

        return capabilities

    def _get_context_window(self, model_id: str) -> int:
        """Get context window for model."""
        model_lower = model_id.lower()
        if "1.5-pro" in model_lower:
            return 2000000
        elif "1.5-flash" in model_lower:
            return 1000000
        return 32768

    def _get_max_output_tokens(self, model_id: str) -> int:
        """Get max output tokens for model."""
        return 8192

    def _get_default_models(self) -> list[ModelInfo]:
        """Get default model list."""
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

    async def __aenter__(self) -> GoogleProvider:
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb) -> None:
        await self.close()