"""JET ENGINE tool dispatcher.

Dispatches tool calls to appropriate handlers with routing and middleware.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from .executor import ToolExecutor, ToolResult
from .registry import ToolRegistry


@dataclass
class DispatchContext:
    """Context for tool dispatch."""

    agent_id: str
    session_id: str
    turn_number: int
    metadata: dict[str, Any] = field(default_factory=dict)


class ToolDispatcher:
    """Dispatches tool calls with middleware support."""

    def __init__(
        self,
        registry: ToolRegistry | None = None,
        executor: ToolExecutor | None = None,
    ):
        self.registry = registry
        self.executor = executor or ToolExecutor(registry)
        self._middleware: list[Callable] = []

    def add_middleware(self, middleware: Callable) -> None:
        """Add middleware to the dispatch pipeline."""
        self._middleware.append(middleware)

    def remove_middleware(self, middleware: Callable) -> bool:
        """Remove middleware from the pipeline."""
        if middleware in self._middleware:
            self._middleware.remove(middleware)
            return True
        return False

    async def dispatch(
        self,
        tool_call: dict[str, Any],
        context: DispatchContext | None = None,
        timeout: float | None = None,
    ) -> ToolResult:
        """Dispatch a tool call through middleware and executor."""
        # Run pre-execution middleware
        for middleware in self._middleware:
            if asyncio.iscoroutinefunction(middleware):
                tool_call = await middleware(tool_call, context, "pre")
            else:
                tool_call = middleware(tool_call, context, "pre")

        # Execute the tool
        result = await self.executor.execute(tool_call, timeout)

        # Run post-execution middleware
        for middleware in self._middleware:
            if asyncio.iscoroutinefunction(middleware):
                result = await middleware(result, context, "post")
            else:
                result = middleware(result, context, "post")

        return result

    async def dispatch_batch(
        self,
        tool_calls: list[dict[str, Any]],
        context: DispatchContext | None = None,
        timeout: float | None = None,
        parallel: bool = True,
    ) -> list[ToolResult]:
        """Dispatch multiple tool calls."""
        if parallel:
            return await self.executor.execute_parallel(tool_calls, timeout)
        else:
            return await self.executor.execute_sequential(tool_calls, timeout)


def dispatch_tool(
    tool_call: dict[str, Any],
    registry: ToolRegistry | None = None,
    timeout: float = 30.0,
    **context,
) -> ToolResult:
    """Convenience function to dispatch a tool."""
    dispatcher = ToolDispatcher(registry)
    return asyncio.create_task(dispatcher.dispatch(tool_call, timeout=timeout))


import asyncio
