"""JET ENGINE context management.

Handles context window management, compression, and optimization.
Adapted from Hermes context_compressor.py.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Optional

from ..agent import ChatMessage
from ..config import ContextConfig
from ..telemetry import trace_event


@dataclass
class ContextWindow:
    """Represents a context window with messages and token counts."""

    messages: list[ChatMessage] = field(default_factory=list)
    total_tokens: int = 0
    max_tokens: int = 4096
    reserved_tokens: int = 500  # Reserve for response

    @property
    def available_tokens(self) -> int:
        """Get available tokens for new messages."""
        return max(0, self.max_tokens - self.reserved_tokens - self.total_tokens)

    @property
    def usage_percent(self) -> float:
        """Get context usage as percentage."""
        if self.max_tokens == 0:
            return 0.0
        return (self.total_tokens / (self.max_tokens - self.reserved_tokens)) * 100

    def is_full(self) -> bool:
        """Check if context window is full."""
        return self.available_tokens <= 0


class ContextManager:
    """Manages conversation context with compression and optimization."""

    def __init__(self, config: Optional[ContextConfig] = None):
        self.config = config or ContextConfig()
        self._token_estimator = self._default_token_estimator

    def set_token_estimator(self, estimator: callable) -> None:
        """Set custom token estimator function."""
        self._token_estimator = estimator

    def _default_token_estimator(self, text: str) -> int:
        """Default token estimation (rough approximation)."""
        # Roughly 4 characters per token for English
        return max(1, len(text) // 4)

    def estimate_tokens(self, messages: list[ChatMessage]) -> int:
        """Estimate total tokens for a list of messages."""
        total = 0
        for msg in messages:
            total += self._token_estimator(msg.content or "")
            if msg.tool_calls:
                for tc in msg.tool_calls:
                    total += self._token_estimator(str(tc))
        return total

    def build_context_window(
        self,
        messages: list[ChatMessage],
        max_tokens: Optional[int] = None,
        reserved_tokens: Optional[int] = None,
        system_instructions: Optional[str] = None,
    ) -> ContextWindow:
        """Build a context window from messages."""
        max_tokens = max_tokens or self.config.max_tokens
        reserved_tokens = reserved_tokens or self.config.reserved_tokens

        window = ContextWindow(
            max_tokens=max_tokens,
            reserved_tokens=reserved_tokens,
        )

        # Add system instructions first if present
        if system_instructions:
            sys_msg = ChatMessage(role="system", content=system_instructions)
            window.messages.append(sys_msg)
            window.total_tokens += self._token_estimator(system_instructions)

        # Add messages in reverse order (most recent first) until full
        for msg in reversed(messages):
            msg_tokens = self._token_estimator(msg.content or "")
            if msg.tool_calls:
                for tc in msg.tool_calls:
                    msg_tokens += self._token_estimator(str(tc))

            if window.total_tokens + msg_tokens > window.max_tokens - window.reserved_tokens:
                break

            window.messages.insert(1 if system_instructions else 0, msg)
            window.total_tokens += msg_tokens

        return window

    def compress_context(
        self,
        messages: list[ChatMessage],
        max_tokens: int,
        strategy: str = "summarize",
        system_instructions: Optional[str] = None,
    ) -> list[ChatMessage]:
        """Compress context to fit within token limit."""
        if not messages:
            return []

        current_tokens = self.estimate_tokens(messages)
        if current_tokens <= max_tokens:
            return messages

        trace_event("context.compress", original_tokens=current_tokens, target_tokens=max_tokens, strategy=strategy)

        if strategy == "summarize":
            return self._compress_summarize(messages, max_tokens, system_instructions)
        elif strategy == "truncate":
            return self._compress_truncate(messages, max_tokens, system_instructions)
        elif strategy == "sliding_window":
            return self._compress_sliding_window(messages, max_tokens, system_instructions)
        else:
            return self._compress_truncate(messages, max_tokens, system_instructions)

    def _compress_summarize(
        self,
        messages: list[ChatMessage],
        max_tokens: int,
        system_instructions: Optional[str],
    ) -> list[ChatMessage]:
        """Compress by summarizing older messages."""
        # Keep system message and most recent messages
        # Summarize the middle section
        if len(messages) <= 3:
            return self._compress_truncate(messages, max_tokens, system_instructions)

        # Keep first (system) and last 2 messages
        keep_count = 3
        if system_instructions and messages and messages[0].role == "system":
            keep_count = 4

        head = messages[:1] if (system_instructions and messages and messages[0].role == "system") else []
        tail = messages[-2:]
        middle = messages[1:-2] if head else messages[:-2]

        if not middle:
            return self._compress_truncate(messages, max_tokens, system_instructions)

        # Create summary message
        summary_content = self._create_summary(middle)
        summary_msg = ChatMessage(role="system", content=f"[Previous conversation summary]: {summary_content}")

        compressed = head + [summary_msg] + tail

        # Recursively compress if still too large
        if self.estimate_tokens(compressed) > max_tokens:
            return self._compress_truncate(compressed, max_tokens, system_instructions)

        return compressed

    def _create_summary(self, messages: list[ChatMessage]) -> str:
        """Create a summary of messages."""
        # Simple extractive summary - in production would use LLM
        user_messages = [m.content for m in messages if m.role == "user" and m.content]
        assistant_messages = [m.content for m in messages if m.role == "assistant" and m.content]

        summary_parts = []
        if user_messages:
            summary_parts.append(f"User asked about: {'; '.join(user_messages[:3])}")
        if assistant_messages:
            summary_parts.append(f"Assistant responded with: {'; '.join(assistant_messages[:3])}")

        return " | ".join(summary_parts)

    def _compress_truncate(
        self,
        messages: list[ChatMessage],
        max_tokens: int,
        system_instructions: Optional[str],
    ) -> list[ChatMessage]:
        """Compress by truncating oldest messages."""
        result = []
        total_tokens = 0

        # Always keep system message if present
        start_idx = 0
        if system_instructions and messages and messages[0].role == "system":
            result.append(messages[0])
            total_tokens += self._token_estimator(messages[0].content or "")
            start_idx = 1

        # Add messages from newest to oldest
        for msg in reversed(messages[start_idx:]):
            msg_tokens = self._token_estimator(msg.content or "")
            if msg.tool_calls:
                for tc in msg.tool_calls:
                    msg_tokens += self._token_estimator(str(tc))

            if total_tokens + msg_tokens > max_tokens:
                break

            result.insert(start_idx, msg)
            total_tokens += msg_tokens

        return result

    def _compress_sliding_window(
        self,
        messages: list[ChatMessage],
        max_tokens: int,
        system_instructions: Optional[str],
    ) -> list[ChatMessage]:
        """Compress using sliding window (keep most recent)."""
        return self._compress_truncate(messages, max_tokens, system_instructions)

    def optimize_for_model(
        self,
        messages: list[ChatMessage],
        model_context_window: int,
        expected_response_tokens: int = 1000,
    ) -> list[ChatMessage]:
        """Optimize context for a specific model's context window."""
        max_tokens = model_context_window - expected_response_tokens - 500  # Safety margin
        return self.compress_context(messages, max_tokens)


class ContextCompressor:
    """High-level context compressor with multiple strategies."""

    def __init__(self, context_manager: Optional[ContextManager] = None):
        self.context_manager = context_manager or ContextManager()

    async def compress_async(
        self,
        messages: list[ChatMessage],
        max_tokens: int,
        strategy: str = "auto",
        **kwargs,
    ) -> list[ChatMessage]:
        """Async version of compress (for LLM-based summarization)."""
        if strategy == "auto":
            strategy = self._select_strategy(messages, max_tokens)

        return self.context_manager.compress_context(messages, max_tokens, strategy, **kwargs)

    def _select_strategy(self, messages: list[ChatMessage], max_tokens: int) -> str:
        """Auto-select compression strategy."""
        total_tokens = self.context_manager.estimate_tokens(messages)
        ratio = total_tokens / max_tokens if max_tokens > 0 else 1

        if ratio > 3:
            return "summarize"
        elif ratio > 1.5:
            return "sliding_window"
        else:
            return "truncate"


__all__ = [
    "ContextWindow",
    "ContextManager",
    "ContextCompressor",
]