"""JET ENGINE tool executor.

Executes tools with timeout, error handling, and parallel/sequential modes.
"""

from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass, field
from typing import Any, Optional

from ..telemetry import trace_event, trace_span
from .registry import ToolRegistry, ToolDefinition


@dataclass
class ToolResult:
    """Result of tool execution."""

    tool_call_id: str
    name: str
    success: bool
    result: Any = None
    error: Optional[str] = None
    duration_ms: float = 0
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_provider_format(self) -> dict[str, Any]:
        """Format for provider tool result message."""
        content = self.result if self.success else f"Error: {self.error}"
        return {
            "role": "tool",
            "tool_call_id": self.tool_call_id,
            "name": self.name,
            "content": str(content),
        }


class ToolExecutor:
    """Executes tools with timeout and error handling."""

    def __init__(
        self,
        registry: Optional[ToolRegistry] = None,
        default_timeout: float = 30.0,
    ):
        self.registry = registry
        self.default_timeout = default_timeout
        self._running_tools: dict[str, asyncio.Task] = {}

    async def execute(
        self,
        tool_call: dict[str, Any],
        timeout: Optional[float] = None,
        **context,
    ) -> ToolResult:
        """Execute a single tool call."""
        tool_call_id = tool_call.get("id", "")
        function = tool_call.get("function", {})
        name = function.get("name", "")
        arguments = function.get("arguments", {})

        if isinstance(arguments, str):
            import json
            try:
                arguments = json.loads(arguments)
            except json.JSONDecodeError:
                arguments = {}

        tool = self.registry.get(name) if self.registry else None
        if not tool:
            return ToolResult(
                tool_call_id=tool_call_id,
                name=name,
                success=False,
                error=f"Tool '{name}' not found",
            )

        if not tool.enabled:
            return ToolResult(
                tool_call_id=tool_call_id,
                name=name,
                success=False,
                error=f"Tool '{name}' is disabled",
            )

        timeout = timeout or self.default_timeout

        # Create task for tracking
        async def _execute_tool():
            with trace_span(f"tool_{name}") as span:
                trace_event("tool.execute.start", tool_name=name, tool_call_id=tool_call_id)
                start_time = time.time()

                try:
                    # Prepare arguments with context
                    kwargs = {**arguments, **context}

                    # Execute with timeout
                    if asyncio.iscoroutinefunction(tool.function):
                        result = await asyncio.wait_for(
                            tool.function(**kwargs),
                            timeout=timeout,
                        )
                    else:
                        # Run sync function in thread pool
                        result = await asyncio.wait_for(
                            asyncio.to_thread(tool.function, **kwargs),
                            timeout=timeout,
                        )

                    duration_ms = (time.time() - start_time) * 1000

                    trace_event(
                        "tool.execute.complete",
                        tool_name=name,
                        tool_call_id=tool_call_id,
                        duration_ms=duration_ms,
                    )

                    return ToolResult(
                        tool_call_id=tool_call_id,
                        name=name,
                        success=True,
                        result=result,
                        duration_ms=duration_ms,
                    )

                except asyncio.CancelledError:
                    duration_ms = (time.time() - start_time) * 1000
                    trace_event("tool.execute.cancelled", tool_name=name, tool_call_id=tool_call_id)
                    return ToolResult(
                        tool_call_id=tool_call_id,
                        name=name,
                        success=False,
                        error="Tool execution cancelled",
                        duration_ms=duration_ms,
                    )

                except asyncio.TimeoutError:
                    duration_ms = (time.time() - start_time) * 1000
                    error = f"Tool '{name}' timed out after {timeout}s"
                    trace_event("tool.execute.timeout", tool_name=name, tool_call_id=tool_call_id)
                    return ToolResult(
                        tool_call_id=tool_call_id,
                        name=name,
                        success=False,
                        error=error,
                        duration_ms=duration_ms,
                    )

                except Exception as e:
                    duration_ms = (time.time() - start_time) * 1000
                    error = f"Tool '{name}' failed: {str(e)}"
                    trace_event("tool.execute.error", tool_name=name, tool_call_id=tool_call_id, error=str(e))
                    return ToolResult(
                        tool_call_id=tool_call_id,
                        name=name,
                        success=False,
                        error=error,
                        duration_ms=duration_ms,
                    )

        # Create and track the task
        task = asyncio.create_task(_execute_tool())
        self._running_tools[tool_call_id] = task
        try:
            return await task
        finally:
            self._running_tools.pop(tool_call_id, None)

    async def execute_parallel(
        self,
        tool_calls: list[dict[str, Any]],
        timeout: Optional[float] = None,
        **context,
    ) -> list[ToolResult]:
        """Execute multiple tools in parallel."""
        if not tool_calls:
            return []

        tasks = [
            self.execute(tc, timeout, **context)
            for tc in tool_calls
        ]

        results = await asyncio.gather(*tasks, return_exceptions=True)

        # Handle any exceptions
        processed = []
        for i, result in enumerate(results):
            if isinstance(result, Exception):
                processed.append(ToolResult(
                    tool_call_id=tool_calls[i].get("id", ""),
                    name=tool_calls[i].get("function", {}).get("name", ""),
                    success=False,
                    error=str(result),
                ))
            else:
                processed.append(result)

        return processed

    async def execute_sequential(
        self,
        tool_calls: list[dict[str, Any]],
        timeout: Optional[float] = None,
        stop_on_error: bool = False,
        **context,
    ) -> list[ToolResult]:
        """Execute multiple tools sequentially."""
        results = []

        for tool_call in tool_calls:
            result = await self.execute(tool_call, timeout, **context)
            results.append(result)

            if stop_on_error and not result.success:
                break

        return results

    async def close(self) -> None:
        """Close executor and cancel running tools."""
        for task in self._running_tools.values():
            task.cancel()
        if self._running_tools:
            await asyncio.gather(*self._running_tools.values(), return_exceptions=True)
        self._running_tools.clear()


async def execute_tool(
    tool_call: dict[str, Any],
    registry: Optional[ToolRegistry] = None,
    timeout: float = 30.0,
    **context,
) -> ToolResult:
    """Convenience function to execute a single tool."""
    executor = ToolExecutor(registry, timeout)
    return await executor.execute(tool_call, **context)


__all__ = [
    "ToolResult",
    "ToolExecutor",
    "execute_tool",
]