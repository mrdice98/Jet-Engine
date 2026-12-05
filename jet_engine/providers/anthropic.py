"""JET ENGINE Anthropic provider implementation."""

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


class AnthropicProvider(BaseProvider):
    """Anthropic Claude API provider."""

    def __init__(
        self,
        name: str = "anthropic",
        api_key: Optional[str] = None,
        base_url: Optional[str] = None,
        organization: Optional[str] = None,
        timeout: float = 60.0,
        max_retries: int = 3,
        extra_headers: Optional[dict[str, str]] = None,
        extra_params: Optional[dict[str, Any]] = None,
    ):
        if base_url is None:
            base_url = "https://api.anthropic.com/v1"

        api_key = api_key or os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("JET_ANTHROPIC_API_KEY")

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
            "claude-3-5-sonnet-20241022",
            "claude-3-5-haiku-20241022",
            "claude-3-opus-20240229",
            "claude-3-sonnet-20240229",
            "claude-3-haiku-20240307",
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
        ]

    def _get_client(self) -> httpx.AsyncClient:
        """Get or create HTTP client."""
        if self._client is None or self._client.is_closed:
            headers = {
                "x-api-key": self.api_key,
                "Content-Type": "application/json",
                "anthropic-version": "2023-06-01",
            }
            if self.extra_headers:
                headers.update(self.extra_headers)

            self._client = httpx.AsyncClient(
                base_url=self.base_url,
                headers=headers,
                timeout=self.timeout,
            )
        return self._client

    def _convert_messages(self, messages: list[ChatMessage]) -> tuple[Optional[str], list[dict[str, Any]]]:
        """Convert internal message format to Anthropic format.
        
        Returns (system_prompt, messages)
        """
        system_prompt = None
        result = []

        for msg in messages:
            if msg.role == "system":
                if system_prompt is None:
                    system_prompt = msg.content or ""
                else:
                    system_prompt += "\n\n" + (msg.content or "")
                continue

            anthropic_msg = {"role": msg.role if msg.role in ("user", "assistant") else "user"}

            content = []
            if msg.content:
                content.append({"type": "text", "text": msg.content})

            if msg.images:
                for img in msg.images:
                    if img.get("type") == "image_url":
                        url = img.get("image_url", {}).get("url", "")
                        if url.startswith("data:"):
                            # Extract base64 data
                            import base64
                            header, data = url.split(",", 1)
                            mime_type = header.split(";")[0].split(":")[1]
                            content.append({
                                "type": "image",
                                "source": {
                                    "type": "base64",
                                    "media_type": mime_type,
                                    "data": data,
                                },
                            })
                        else:
                            content.append({
                                "type": "image",
                                "source": {
                                    "type": "url",
                                    "url": url,
                                },
                            })
                    elif img.get("type") == "base64":
                        content.append({
                            "type": "image",
                            "source": {
                                "type": "base64",
                                "media_type": img.get("mime_type", "image/png"),
                                "data": img.get("data", ""),
                            },
                        })

            if msg.tool_calls:
                for tc in msg.tool_calls:
                    if tc.get("type") == "function":
                        func = tc.get("function", {})
                        content.append({
                            "type": "tool_use",
                            "id": tc.get("id", ""),
                            "name": func.get("name", ""),
                            "input": func.get("arguments", {}),
                        })

            if msg.tool_call_id:
                # This is a tool result
                content.append({
                    "type": "tool_result",
                    "tool_use_id": msg.tool_call_id,
                    "content": msg.content or "",
                })
                anthropic_msg["role"] = "user"

            anthropic_msg["content"] = content if len(content) > 1 else (content[0] if content else "")
            result.append(anthropic_msg)

        return system_prompt, result

    def _convert_tools(self, tools: Optional[list[ToolDefinition]]) -> Optional[list[dict[str, Any]]]:
        """Convert internal tool format to Anthropic format."""
        if not tools:
            return None

        return [
            {
                "name": tool.name,
                "description": tool.description,
                "input_schema": tool.parameters,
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
        system_prompt, messages = self._convert_messages(request.messages)

        payload = {
            "model": request.model,
            "messages": messages,
            "max_tokens": request.max_tokens or 4096,
            "temperature": request.temperature,
            "top_p": request.top_p,
            "stream": False,
        }

        if system_prompt:
            payload["system"] = system_prompt

        if request.stop:
            payload["stop_sequences"] = request.stop

        if request.tools:
            payload["tools"] = self._convert_tools(request.tools)
        if request.tool_choice:
            payload["tool_choice"] = request.tool_choice

        payload.update(self.extra_params)
        payload.update(request.extra_params)

        response = await client.post("/messages", json=payload)
        response.raise_for_status()
        data = response.json()

        # Convert response to standard format
        choices = []
        for idx, content in enumerate(data.get("content", [])):
            choice = {"index": idx, "message": {"role": "assistant", "content": ""}}
            if content.get("type") == "text":
                choice["message"]["content"] = content.get("text", "")
            elif content.get("type") == "tool_use":
                choice["message"]["tool_calls"] = [{
                    "id": content.get("id", ""),
                    "type": "function",
                    "function": {
                        "name": content.get("name", ""),
                        "arguments": json.dumps(content.get("input", {})),
                    },
                }]
            choices.append(choice)

        return ChatCompletionResponse(
            id=data.get("id", ""),
            model=data.get("model", request.model),
            choices=choices,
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
        system_prompt, messages = self._convert_messages(request.messages)

        payload = {
            "model": request.model,
            "messages": messages,
            "max_tokens": request.max_tokens or 4096,
            "temperature": request.temperature,
            "top_p": request.top_p,
            "stream": True,
        }

        if system_prompt:
            payload["system"] = system_prompt

        if request.stop:
            payload["stop_sequences"] = request.stop

        if request.tools:
            payload["tools"] = self._convert_tools(request.tools)
        if request.tool_choice:
            payload["tool_choice"] = request.tool_choice

        payload.update(self.extra_params)
        payload.update(request.extra_params)

        async with client.stream("POST", "/messages", json=payload) as response:
            response.raise_for_status()
            current_content = []
            current_tool_use = None

            async for line in response.aiter_lines():
                if not line.strip():
                    continue
                if line.startswith("data: "):
                    line = line[6:]
                if line.strip() == "[DONE]":
                    break
                try:
                    import json
                    data = json.loads(line)

                    event_type = data.get("type", "")
                    if event_type == "message_start":
                        continue
                    elif event_type == "content_block_start":
                        block = data.get("content_block", {})
                        if block.get("type") == "tool_use":
                            current_tool_use = {
                                "id": block.get("id", ""),
                                "name": block.get("name", ""),
                                "input": "",
                            }
                    elif event_type == "content_block_delta":
                        delta = data.get("delta", {})
                        if delta.get("type") == "text_delta":
                            yield ChatCompletionChunk(
                                id=data.get("message_id", ""),
                                model=request.model,
                                choices=[{
                                    "index": 0,
                                    "delta": {"content": delta.get("text", "")},
                                }],
                            )
                        elif delta.get("type") == "input_json_delta":
                            if current_tool_use:
                                current_tool_use["input"] += delta.get("partial_json", "")
                    elif event_type == "content_block_stop":
                        if current_tool_use:
                            yield ChatCompletionChunk(
                                id=data.get("message_id", ""),
                                model=request.model,
                                choices=[{
                                    "index": 0,
                                    "delta": {
                                        "tool_calls": [{
                                            "id": current_tool_use["id"],
                                            "type": "function",
                                            "function": {
                                                "name": current_tool_use["name"],
                                                "arguments": current_tool_use["input"],
                                            },
                                        }],
                                    },
                                }],
                            )
                            current_tool_use = None
                    elif event_type == "message_delta":
                        usage = data.get("usage", {})
                        if usage:
                            yield ChatCompletionChunk(
                                id=data.get("message_id", ""),
                                model=request.model,
                                choices=[],
                                usage={"input_tokens": usage.get("input_tokens", 0), "output_tokens": usage.get("output_tokens", 0)},
                            )
                except json.JSONDecodeError:
                    continue

    async def list_models(self) -> list[ModelInfo]:
        """List available models from the provider."""
        if self._models_loaded and self._models:
            return list(self._models.values())

        # Anthropic doesn't have a models endpoint, use defaults
        return self._get_default_models()

    def _infer_capabilities(self, model_id: str) -> list[ProviderCapability]:
        """Infer model capabilities from model ID."""
        capabilities = [
            ProviderCapability.CHAT_COMPLETION,
            ProviderCapability.STREAMING,
            ProviderCapability.TOOL_CALLING,
            ProviderCapability.VISION,
            ProviderCapability.STRUCTURED_OUTPUT,
        ]

        model_lower = model_id.lower()
        if "3-5" in model_lower or "opus" in model_lower:
            capabilities.append(ProviderCapability.REASONING)

        return capabilities

    def _get_context_window(self, model_id: str) -> int:
        """Get context window for model."""
        model_lower = model_id.lower()
        if "3-5" in model_lower or "opus" in model_lower:
            return 200000
        return 200000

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

    async def __aenter__(self) -> AnthropicProvider:
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb) -> None:
        await self.close()