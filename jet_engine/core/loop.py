"""JET ENGINE core conversation loop.

Adapted from Hermes conversation_loop.py for JET ENGINE architecture.
"""

from __future__ import annotations

import asyncio
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, AsyncIterator, Callable, Optional

from ..agent import Agent, AgentSession, ChatMessage
from ..config import AgentConfig
from ..exceptions import AgentRuntimeError, ToolExecutionError
from ..providers import BaseProvider, ChatCompletionRequest, ChatMessage as ProviderChatMessage
from ..tools import ToolExecutor, ToolRegistry
from ..telemetry import trace_event, trace_span


@dataclass
class LoopConfig:
    """Configuration for conversation loop."""

    max_turns: int = 10
    max_tokens: Optional[int] = None
    temperature: float = 0.7
    stop_on_tool_error: bool = False
    enable_tool_calling: bool = True
    tool_timeout: float = 30.0
    parallel_tools: bool = True


@dataclass
class TurnResult:
    """Result of a single conversation turn."""

    turn_number: int
    user_message: Optional[str] = None
    assistant_message: Optional[str] = None
    tool_calls: list[dict[str, Any]] = field(default_factory=list)
    tool_results: list[dict[str, Any]] = field(default_factory=list)
    error: Optional[str] = None
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class LoopResult:
    """Result of a full conversation loop."""

    session: AgentSession
    turns: list[TurnResult] = field(default_factory=list)
    final_response: Optional[str] = None
    total_tokens: int = 0
    total_duration_ms: float = 0
    error: Optional[str] = None


class ConversationLoop:
    """Core conversation loop for agent execution."""

    def __init__(
        self,
        agent: Agent,
        config: Optional[LoopConfig] = None,
        tool_registry: Optional[ToolRegistry] = None,
        tool_executor: Optional[ToolExecutor] = None,
    ):
        self.agent = agent
        self.config = config or LoopConfig()
        self.tool_registry = tool_registry or ToolRegistry()
        self.tool_executor = tool_executor or ToolExecutor(self.tool_registry)
        self._turn_handlers: list[Callable] = []
        self._logger = agent._logger

    def add_turn_handler(self, handler: Callable) -> None:
        """Add a handler to be called at the end of each turn."""
        self._turn_handlers.append(handler)

    async def run(
        self,
        message: str,
        *,
        max_turns: Optional[int] = None,
        stream: bool = False,
    ) -> LoopResult:
        """Run the conversation loop with a user message."""
        session = self.agent.get_session()
        turns = []
        total_tokens = 0
        start_time = datetime.now()

        max_turns = max_turns or self.config.max_turns

        # Add user message
        session.messages.append(ChatMessage(role="user", content=message))

        for turn_num in range(1, max_turns + 1):
            with trace_span(f"turn_{turn_num}") as span:
                turn_result = await self._execute_turn(turn_num, stream)
                turns.append(turn_result)

                # Check for termination conditions
                if turn_result.error and self.config.stop_on_tool_error:
                    break

                if not turn_result.tool_calls and turn_result.assistant_message:
                    # No tool calls, conversation complete
                    break

                # Call turn handlers
                for handler in self._turn_handlers:
                    try:
                        await handler(turn_result, session)
                    except Exception as e:
                        self._logger.warning(f"Turn handler error: {e}")

                # Update token count
                if turn_result.metadata.get("usage"):
                    total_tokens += turn_result.metadata["usage"].get("total_tokens", 0)

        duration_ms = (datetime.now() - start_time).total_seconds() * 1000

        # Get final response
        final_response = None
        for turn in reversed(turns):
            if turn.assistant_message:
                final_response = turn.assistant_message
                break

        return LoopResult(
            session=session,
            turns=turns,
            final_response=final_response,
            total_tokens=total_tokens,
            total_duration_ms=duration_ms,
        )

    async def run_stream(
        self,
        message: str,
        *,
        max_turns: Optional[int] = None,
    ) -> AsyncIterator[str]:
        """Run the conversation loop with streaming."""
        session = self.agent.get_session()
        max_turns = max_turns or self.config.max_turns

        session.messages.append(ChatMessage(role="user", content=message))

        for turn_num in range(1, max_turns + 1):
            turn_result = await self._execute_turn_stream(turn_num)
            
            # Yield assistant content as it streams
            if turn_result.assistant_message:
                yield turn_result.assistant_message

            if not turn_result.tool_calls:
                break

            # Execute tools and continue
            if turn_result.tool_calls:
                # Tool execution happens in _execute_turn_stream
                pass

    async def _execute_turn(
        self,
        turn_number: int,
        stream: bool = False,
    ) -> TurnResult:
        """Execute a single conversation turn."""
        turn_result = TurnResult(turn_number=turn_number)

        try:
            # Build request with tools if enabled
            tools = None
            if self.config.enable_tool_calling:
                tools = self.tool_registry.get_tool_definitions()

            # Get provider and make request
            provider = self.agent.provider
            request = ChatCompletionRequest(
                model=self.agent.config.default_model,
                messages=self.agent.get_history(),
                temperature=self.config.temperature,
                max_tokens=self.config.max_tokens,
                stream=stream,
                tools=tools,
            )

            with trace_span("provider_request"):
                if stream:
                    async for chunk in provider.chat_completion_stream(request):
                        if chunk.choices:
                            delta = chunk.choices[0].get("delta", {})
                            if "content" in delta and delta["content"]:
                                if turn_result.assistant_message is None:
                                    turn_result.assistant_message = ""
                                turn_result.assistant_message += delta["content"]
                            if "tool_calls" in delta:
                                for tc in delta["tool_calls"]:
                                    turn_result.tool_calls.append(tc)
                else:
                    completion = await provider.chat_completion(request)
                    
                    if completion.choices:
                        choice = completion.choices[0]
                        if "message" in choice:
                            msg = choice["message"]
                            turn_result.assistant_message = msg.get("content", "") or ""
                            if "tool_calls" in msg:
                                turn_result.tool_calls = msg["tool_calls"]
                        elif "delta" in choice:
                            delta = choice["delta"]
                            turn_result.assistant_message = delta.get("content", "") or ""
                            if "tool_calls" in delta:
                                turn_result.tool_calls = delta["tool_calls"]

                    turn_result.metadata["usage"] = completion.usage
                    turn_result.metadata["model"] = completion.model

            # Execute tool calls if any
            if turn_result.tool_calls:
                tool_results = await self._execute_tools(turn_result.tool_calls)
                turn_result.tool_results = tool_results

                # Add tool results to session
                for result in tool_results:
                    self.agent.session.messages.append(ChatMessage(
                        role="tool",
                        content=result.get("content", ""),
                        tool_call_id=result.get("tool_call_id"),
                        name=result.get("name"),
                    ))

            # Add assistant message to session
            if turn_result.assistant_message:
                self.agent.session.messages.append(ChatMessage(
                    role="assistant",
                    content=turn_result.assistant_message,
                    tool_calls=turn_result.tool_calls if turn_result.tool_calls else None,
                ))

        except Exception as e:
            turn_result.error = str(e)
            self._logger.error(f"Turn {turn_number} error: {e}")

        return turn_result

    async def _execute_turn_stream(
        self,
        turn_number: int,
    ) -> TurnResult:
        """Execute a single conversation turn with streaming."""
        return await self._execute_turn(turn_number, stream=True)

    async def _execute_tools(self, tool_calls: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Execute tool calls."""
        if not tool_calls:
            return []

        if self.config.parallel_tools and len(tool_calls) > 1:
            return await self.tool_executor.execute_parallel(
                tool_calls,
                timeout=self.config.tool_timeout,
            )
        else:
            return await self.tool_executor.execute_sequential(
                tool_calls,
                timeout=self.config.tool_timeout,
            )

    async def close(self) -> None:
        """Close the loop and its resources."""
        await self.tool_executor.close()


async def create_conversation_loop(
    agent: Agent,
    config: Optional[LoopConfig] = None,
    tool_registry: Optional[ToolRegistry] = None,
) -> ConversationLoop:
    """Factory function to create a conversation loop."""
    return ConversationLoop(agent, config, tool_registry)