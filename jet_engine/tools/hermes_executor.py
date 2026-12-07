"""Hermes-derived tool executor for JET ENGINE.

This module adapts the Hermes Agent tool execution logic for use in JET ENGINE.
Original Hermes source: agent/tool_executor.py, agent/inline_tool_executors.py
Upstream commit: 208955c (chore: finalize v0.2.0 release preparation)
License: MIT (see LICENSE and NOTICE files)
"""

from __future__ import annotations

import asyncio
import concurrent.futures
import contextlib
import json
import logging
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ..telemetry import trace_event, trace_span
from .registry import ToolRegistry

logger = logging.getLogger(__name__)


@dataclass
class ToolResult:
    """Result of tool execution."""

    tool_call_id: str
    name: str
    success: bool
    result: Any = None
    error: str | None = None
    duration_ms: float = 0
    metadata: dict[str, Any] = None

    def __post_init__(self):
        if self.metadata is None:
            self.metadata = {}

    def to_provider_format(self) -> dict[str, Any]:
        """Format for provider tool result message."""
        content = self.result if self.success else f"Error: {self.error}"
        return {
            "role": "tool",
            "tool_call_id": self.tool_call_id,
            "name": self.name,
            "content": str(content),
        }


@dataclass
class _ToolCallRef:
    """Identity of one tool call as every hook / result message sees it."""

    name: str
    args: dict
    task_id: str
    call_id: str
    trace: list

    def middleware_kwargs(self) -> dict[str, Any]:
        return {
            "function_name": self.name,
            "function_args": self.args,
            "effective_task_id": self.task_id,
            "tool_call_id": self.call_id,
            "middleware_trace": self.trace,
        }


def _parse_tool_arguments(raw_arguments: Any) -> tuple[dict, str | None]:
    """Parse model-emitted arguments without repairing or coercing them."""
    try:
        arguments = json.loads(raw_arguments)
    except (json.JSONDecodeError, TypeError):
        arguments = None
    if isinstance(arguments, dict):
        return arguments, None
    return {}, json.dumps(
        {"error": "Invalid tool arguments", "message": "Tool arguments must be a valid JSON object; tool was not executed."},
        ensure_ascii=False,
    )


def _canonical_tool_name(function_name: str) -> str:
    """Map legacy tool-name aliases BEFORE agent-loop dispatch."""
    _LEGACY_TOOL_ALIASES = {
        "file_read": "read_file",
        "file_write": "write_file",
        "file_list": "list_files",
        "shell": "run_command",
    }
    return _LEGACY_TOOL_ALIASES.get(function_name, function_name)


def _ensure_file_checkpoint(agent, function_name: str, function_args: dict, effective_task_id: str) -> None:
    """Checkpoint the same workspace path that the file tool will mutate."""
    file_path = function_args.get("path", "")
    if not file_path:
        return

    try:
        from ..security import is_nt_namespace_path
    except ImportError:
        def is_nt_namespace_path(p: str) -> bool:
            return p.startswith("\\\\?\\") or p.startswith("\\\\.\\")

    if is_nt_namespace_path(file_path):
        return

    resolved_path = Path(file_path).resolve()
    if hasattr(agent, '_checkpoint_mgr') and agent._checkpoint_mgr and agent._checkpoint_mgr.enabled:
        try:
            agent._checkpoint_mgr.ensure_checkpoint(
                agent._checkpoint_mgr.get_working_dir_for_path(str(resolved_path)),
                f"before {function_name}"
            )
        except Exception as exc:
            logger.debug("checkpoint failed for %s: %s", function_name, exc)


_MAX_TOOL_WORKERS = 8
_DEFAULT_CONCURRENT_TOOL_TIMEOUT_S = 420.0
_START_ORDER_GATE_TIMEOUT_S = 120.0
_TOOL_ACTIVITY_HEARTBEAT_INTERVAL_S = 30.0
_SEQUENTIAL_INTERRUPT_POLL_SECONDS = 1.0


class _ConcurrentToolAuthorizationGate:
    """Serialize policy prompts and exclude human approval waits from batch deadlines."""

    def __init__(self, *, lock_timeout: float | None = None, session_key: str | None = None) -> None:
        self._serialization_lock = threading.Lock()
        self._lock_timeout = lock_timeout or _START_ORDER_GATE_TIMEOUT_S
        self._session_key = session_key

    def run(self, callback):
        if not self._serialization_lock.acquire(timeout=self._lock_timeout):
            logger.warning("authorization gate lock not acquired after %.1fs; running prompt unserialized", self._lock_timeout)
            return callback()
        try:
            return callback()
        finally:
            self._serialization_lock.release()


@contextlib.contextmanager
def _registered_tool_worker(agent):
    """Track this worker tid for interrupt fan-out."""
    tid = threading.current_thread().ident
    if hasattr(agent, '_tool_worker_threads_lock'):
        with agent._tool_worker_threads_lock:
            agent._tool_worker_threads.add(tid)
    try:
        yield tid
    finally:
        if hasattr(agent, '_tool_worker_threads_lock'):
            with agent._tool_worker_threads_lock:
                agent._tool_worker_threads.discard(tid)


def _run_tool_activity_heartbeat(
    agent,
    stop_event: threading.Event,
    label: str,
    interval: float = _TOOL_ACTIVITY_HEARTBEAT_INTERVAL_S,
    worker_tid: int | None = None,
) -> None:
    """Daemon thread stamping agent._touch_activity every interval seconds until stop_event is set."""
    try:
        while not stop_event.wait(interval):
            if worker_tid and hasattr(agent, '_is_interrupted') and agent._is_interrupted(worker_tid):
                return
            if hasattr(agent, '_touch_activity'):
                agent._touch_activity(label)
    except Exception:
        pass


async def _run_with_activity_heartbeat(agent, function_name: str, fn):
    """Run fn() under the activity heartbeat."""
    stop = threading.Event()
    thread = threading.Thread(
        target=_run_tool_activity_heartbeat,
        args=(agent, stop, f"tool running: {function_name}"),
        kwargs={"interval": _TOOL_ACTIVITY_HEARTBEAT_INTERVAL_S, "worker_tid": threading.current_thread().ident},
        daemon=True,
        name=f"tool-activity-hb-{function_name[:24]}",
    )
    thread.start()
    try:
        return await fn()
    finally:
        stop.set()
        thread.join(timeout=2.0)


def _redact_tool_args_for_display(function_name: str, function_args: dict) -> dict | None:
    """Redact sensitive arguments for display."""
    sensitive_keys = {"api_key", "password", "secret", "token", "authorization"}
    redacted = {}
    for k, v in function_args.items():
        if k.lower() in sensitive_keys:
            redacted[k] = "***REDACTED***"
        else:
            redacted[k] = v
    return redacted if redacted != function_args else None


def _build_tool_preview(function_name: str, function_args: dict) -> str:
    """Build a short preview of tool arguments for display."""
    try:
        return json.dumps(function_args, ensure_ascii=False)[:200]
    except Exception:
        return str(function_args)[:200]


def _preview(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[:limit] + "…"


def _is_destructive_command(command: str) -> bool:
    """Check if a terminal command is potentially destructive."""
    destructive_patterns = ["rm ", "del ", "format ", "mkfs ", "dd ", "> /dev/", "shutdown", "reboot", "kill -9"]
    cmd_lower = command.lower().strip()
    return any(cmd_lower.startswith(p) or p in cmd_lower for p in destructive_patterns)


def _begin_tool_execution(agent, ref: _ToolCallRef, display_index: int | None) -> None:
    """Run user-visible and checkpoint preflight on final tool arguments."""
    function_name, function_args, effective_task_id, tool_call_id = ref.name, ref.args, ref.task_id, ref.call_id
    display_args = _redact_tool_args_for_display(function_name, function_args) or function_args

    if hasattr(agent, 'verbose_logging') and agent.verbose_logging:
        prefix = f"Tool {display_index}" if display_index is not None else "Tool"
        print(f"  [TOOL] {prefix}: {function_name}({list(display_args.keys())})")
        print(f"    Args: {json.dumps(display_args, indent=2, ensure_ascii=False)}")
    else:
        prefix = f"Tool {display_index}" if display_index is not None else "Tool"
        print(f"  [TOOL] {prefix}: {function_name}({list(function_args.keys())}) - {_preview(json.dumps(display_args, ensure_ascii=False), 120)}")

    agent._current_tool = function_name
    if hasattr(agent, '_touch_activity'):
        agent._touch_activity(f"executing tool: {function_name}")

    if hasattr(agent, 'tool_progress_callback') and agent.tool_progress_callback:
        try:
            preview = _build_tool_preview(function_name, display_args)
            agent.tool_progress_callback("tool.started", function_name, preview, display_args)
        except Exception as callback_error:
            logging.debug("Tool progress callback error: %s", callback_error)

    if hasattr(agent, 'tool_start_callback') and agent.tool_start_callback:
        try:
            agent.tool_start_callback(tool_call_id, function_name, display_args)
        except Exception as callback_error:
            logging.debug("Tool start callback error: %s", callback_error)

    _ensure_file_checkpoint(agent, function_name, function_args, effective_task_id)


def _emit_tool_complete_and_risk(agent, ref: _ToolCallRef, result, risk_metadata, blocked: bool) -> None:
    """Emit terminal post_tool_call hook and any risk metadata."""
    function_name, function_args, effective_task_id, tool_call_id = ref.name, ref.args, ref.task_id, ref.call_id
    display_args = _redact_tool_args_for_display(function_name, function_args) or function_args

    if hasattr(agent, 'tool_progress_callback') and agent.tool_progress_callback:
        try:
            status = "blocked" if blocked else ("error" if isinstance(result, str) and result.startswith("Error") else "completed")
            preview = _build_tool_preview(function_name, display_args)
            agent.tool_progress_callback(f"tool.{status}", function_name, preview, display_args, result)
        except Exception as callback_error:
            logging.debug("Tool progress callback error: %s", callback_error)

    if hasattr(agent, 'tool_end_callback') and agent.tool_end_callback:
        try:
            agent.tool_end_callback(tool_call_id, function_name, result, blocked)
        except Exception as callback_error:
            logging.debug("Tool end callback error: %s", callback_error)


class HermesToolExecutor:
    """Hermes-derived tool executor with checkpointing, parallel execution, and activity heartbeats.

    Adapts Hermes Agent's tool_executor.py for JET ENGINE's architecture.
    """

    def __init__(
        self,
        registry: ToolRegistry | None = None,
        default_timeout: float = 30.0,
        max_workers: int = _MAX_TOOL_WORKERS,
    ):
        self.registry = registry
        self.default_timeout = default_timeout
        self.max_workers = max_workers
        self._running_tools: dict[str, asyncio.Task] = {}
        self._executor: concurrent.futures.ThreadPoolExecutor | None = None

    def _get_thread_pool(self) -> concurrent.futures.ThreadPoolExecutor:
        if self._executor is None:
            self._executor = concurrent.futures.ThreadPoolExecutor(max_workers=self.max_workers)
        return self._executor

    async def execute(
        self,
        tool_call: dict[str, Any],
        timeout: float | None = None,
        agent: Any = None,
        task_id: str = "default",
        **context,
    ) -> ToolResult:
        """Execute a single tool call with Hermes-derived logic."""
        tool_call_id = tool_call.get("id", "")
        function = tool_call.get("function", {})
        name = function.get("name", "")
        arguments = function.get("arguments", {})

        if isinstance(arguments, str):
            arguments, parse_error = _parse_tool_arguments(arguments)
            if parse_error:
                return ToolResult(
                    tool_call_id=tool_call_id,
                    name=name,
                    success=False,
                    error=parse_error,
                )

        name = _canonical_tool_name(name)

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

        # Create Hermes-style tool call reference
        ref = _ToolCallRef(
            name=name,
            args=arguments,
            task_id=task_id,
            call_id=tool_call_id,
            trace=[],
        )

        # Begin execution (checkpoint, display, callbacks)
        if agent:
            _begin_tool_execution(agent, ref, display_index=None)

        async def _execute_tool():
            with trace_span(f"tool_{name}") as span:
                trace_event("tool.execute.start", tool_name=name, tool_call_id=tool_call_id)
                start_time = time.time()

                try:
                    # Prepare arguments with context
                    kwargs = {**arguments, **context}

                    # Execute with timeout, wrapped with activity heartbeat for long-running tools
                    async def _run_tool():
                        if asyncio.iscoroutinefunction(tool.function):
                            return await tool.function(**kwargs)
                        else:
                            # Run sync function in thread pool
                            loop = asyncio.get_event_loop()
                            return await loop.run_in_executor(
                                self._get_thread_pool(),
                                lambda: tool.function(**kwargs)
                            )

                    # Wrap with activity heartbeat if agent supports it
                    if agent and hasattr(agent, '_touch_activity'):
                        result = await asyncio.wait_for(
                            _run_with_activity_heartbeat(agent, name, _run_tool),
                            timeout=timeout,
                        )
                    else:
                        result = await asyncio.wait_for(_run_tool(), timeout=timeout)

                    duration_ms = (time.time() - start_time) * 1000

                    trace_event(
                        "tool.execute.complete",
                        tool_name=name,
                        tool_call_id=tool_call_id,
                        duration_ms=duration_ms,
                    )

                    if agent:
                        _emit_tool_complete_and_risk(agent, ref, result, {}, blocked=False)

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
                    error_result = "Tool execution cancelled"
                    if agent:
                        _emit_tool_complete_and_risk(agent, ref, error_result, {}, blocked=True)
                    return ToolResult(
                        tool_call_id=tool_call_id,
                        name=name,
                        success=False,
                        error=error_result,
                        duration_ms=duration_ms,
                    )

                except TimeoutError:
                    duration_ms = (time.time() - start_time) * 1000
                    error = f"Tool '{name}' timed out after {timeout}s"
                    trace_event("tool.execute.timeout", tool_name=name, tool_call_id=tool_call_id)
                    if agent:
                        _emit_tool_complete_and_risk(agent, ref, error, {}, blocked=True)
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
                    if agent:
                        _emit_tool_complete_and_risk(agent, ref, error, {}, blocked=True)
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
        timeout: float | None = None,
        agent: Any = None,
        task_id: str = "default",
        approval_callback: Callable | None = None,
        guardrails: Any | None = None,
        **context,
    ) -> list[ToolResult]:
        """Execute multiple tools in parallel with Hermes-derived concurrent execution.

        If guardrails and approval_callback are provided, authorization prompts
        are serialized through a shared gate while actual tool execution runs in parallel.
        """
        if not tool_calls:
            return []

        # Create authorization gate for the batch (Hermes pattern)
        auth_gate = _ConcurrentToolAuthorizationGate()

        async def execute_with_gate(tc, index):
            tool_call_id = tc.get("id", "")
            function = tc.get("function", {})
            name = function.get("name", "")
            arguments = function.get("arguments", {})

            if isinstance(arguments, str):
                arguments, parse_error = _parse_tool_arguments(arguments)
                if parse_error:
                    return ToolResult(
                        tool_call_id=tool_call_id,
                        name=name,
                        success=False,
                        error=parse_error,
                    )

            name = _canonical_tool_name(name)

            # If guardrails provided, check authorization through the gate
            # This serializes approval prompts while allowing execution to proceed in parallel
            if guardrails and approval_callback:
                category = getattr(tc, "category", "") or ""

                # Run authorization check through gate
                def _check_auth():
                    return auth_gate.run(lambda: asyncio.run(
                        guardrails.enforce(name, category, arguments, approval_callback)
                    ))

                # Run in thread to avoid blocking event loop
                loop = asyncio.get_event_loop()
                allowed, error = await loop.run_in_executor(None, _check_auth)

                if not allowed:
                    return ToolResult(
                        tool_call_id=tool_call_id,
                        name=name,
                        success=False,
                        error=error or f"Tool '{name}' denied by guardrails",
                    )

            return await self.execute(tc, timeout, agent=agent, task_id=task_id, **context)

        tasks = [
            execute_with_gate(tc, i)
            for i, tc in enumerate(tool_calls)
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
        timeout: float | None = None,
        stop_on_error: bool = False,
        agent: Any = None,
        task_id: str = "default",
        **context,
    ) -> list[ToolResult]:
        """Execute multiple tools sequentially."""
        results = []

        for i, tool_call in enumerate(tool_calls):
            result = await self.execute(tool_call, timeout, agent=agent, task_id=task_id, **context)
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

        if self._executor:
            self._executor.shutdown(wait=False)
            self._executor = None


async def execute_tool(
    tool_call: dict[str, Any],
    registry: ToolRegistry | None = None,
    timeout: float = 30.0,
    agent: Any = None,
    task_id: str = "default",
    **context,
) -> ToolResult:
    """Convenience function to execute a single tool using Hermes-derived executor."""
    executor = HermesToolExecutor(registry, timeout)
    return await executor.execute(tool_call, agent=agent, task_id=task_id, **context)


__all__ = [
    "ToolResult",
    "HermesToolExecutor",
    "execute_tool",
]
