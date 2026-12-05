"""JET ENGINE built-in tools.

Common tools available to all agents with safety controls.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any, Optional, Callable

from ..tools.registry import ToolRegistry, register_tool, ToolDefinition
from ..telemetry import trace_event
from ..security import validate_input, SecurityPolicy


# Global approval callback for sensitive operations
_approval_callback: Optional[Callable[[str, dict], bool]] = None
_workspace_root: Optional[Path] = None


def set_approval_callback(callback: Callable[[str, dict], bool]) -> None:
    """Set the approval callback for sensitive operations."""
    global _approval_callback
    _approval_callback = callback


def set_workspace_root(path: str) -> None:
    """Set the workspace root for filesystem operations."""
    global _workspace_root
    _workspace_root = Path(path).resolve()


def _check_workspace(path: str) -> Path:
    """Check if path is within workspace root."""
    target = Path(path).resolve()
    if _workspace_root is not None:
        try:
            target.relative_to(_workspace_root)
        except ValueError:
            raise PermissionError(f"Path {path} is outside workspace root {_workspace_root}")
    return target


def _request_approval(operation: str, details: dict) -> bool:
    """Request approval for sensitive operation."""
    if _approval_callback is None:
        # No approval callback - deny by default for safety
        trace_event("tool.approval_denied", operation=operation, reason="no_callback")
        return False
    return _approval_callback(operation, details)


@register_tool(name="read_file", description="Read contents of a file", category="file")
def read_file(path: str, encoding: str = "utf-8") -> str:
    """Read a file and return its contents with path validation."""
    # Validate path
    validate_input(path, "file_path", SecurityPolicy.STRICT)
    target = _check_workspace(path)
    
    trace_event("tool.read_file", path=str(target))
    with open(target, "r", encoding=encoding) as f:
        return f.read()


@register_tool(name="write_file", description="Write content to a file", category="file")
def write_file(path: str, content: str, encoding: str = "utf-8") -> str:
    """Write content to a file with path validation and approval."""
    # Validate path
    validate_input(path, "file_path", SecurityPolicy.STRICT)
    target = _check_workspace(path)
    
    # Request approval for write operations
    if not _request_approval("file_write", {"path": str(target), "size": len(content)}):
        raise PermissionError(f"File write not approved: {target}")
    
    trace_event("tool.write_file", path=str(target))
    target.parent.mkdir(parents=True, exist_ok=True)
    with open(target, "w", encoding=encoding) as f:
        f.write(content)
    return f"Written to {target}"


@register_tool(name="list_files", description="List files in a directory", category="file")
def list_files(path: str = ".", pattern: str = "*") -> list[str]:
    """List files matching pattern in directory with path validation."""
    # Validate path
    validate_input(path, "file_path", SecurityPolicy.STRICT)
    target = _check_workspace(path)
    
    trace_event("tool.list_files", path=str(target), pattern=pattern)
    return [str(f) for f in target.glob(pattern)]


@register_tool(name="run_command", description="Run a shell command", category="system")
def run_command(command: str, cwd: Optional[str] = None, timeout: int = 30) -> dict[str, Any]:
    """Run a shell command with approval and safety checks."""
    # Validate command
    validate_input(command, "command", SecurityPolicy.STRICT)
    
    # Check workspace for cwd
    if cwd:
        cwd = str(_check_workspace(cwd))
    
    # Request approval for command execution
    if not _request_approval("command_run", {"command": command, "cwd": cwd, "timeout": timeout}):
        raise PermissionError(f"Command execution not approved: {command}")
    
    trace_event("tool.run_command", command=command, cwd=cwd)
    result = subprocess.run(
        command,
        shell=True,
        cwd=cwd,
        capture_output=True,
        text=True,
        timeout=timeout,
    )
    return {
        "stdout": result.stdout,
        "stderr": result.stderr,
        "returncode": result.returncode,
    }


@register_tool(name="http_get", description="Make an HTTP GET request", category="network")
def http_get(url: str, headers: Optional[dict[str, str]] = None, timeout: int = 30) -> dict[str, Any]:
    """Make an HTTP GET request with URL validation."""
    # Basic URL validation
    if not url.startswith(("http://", "https://")):
        raise ValueError("URL must start with http:// or https://")
    
    trace_event("tool.http_get", url=url)
    
    import urllib.request
    req = urllib.request.Request(url, headers=headers or {})
    with urllib.request.urlopen(req, timeout=timeout) as response:
        return {
            "status": response.status,
            "headers": dict(response.headers),
            "body": response.read().decode("utf-8"),
        }


@register_tool(name="http_post", description="Make an HTTP POST request", category="network")
def http_post(
    url: str,
    data: Optional[dict[str, Any]] = None,
    headers: Optional[dict[str, str]] = None,
    timeout: int = 30,
) -> dict[str, Any]:
    """Make an HTTP POST request with URL validation."""
    # Basic URL validation
    if not url.startswith(("http://", "https://")):
        raise ValueError("URL must start with http:// or https://")
    
    trace_event("tool.http_post", url=url)
    
    import urllib.request
    import json as json_module
    req_data = json_module.dumps(data).encode("utf-8") if data else None
    req_headers = {"Content-Type": "application/json", **(headers or {})}
    
    req = urllib.request.Request(url, data=req_data, headers=req_headers, method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as response:
        return {
            "status": response.status,
            "headers": dict(response.headers),
            "body": response.read().decode("utf-8"),
        }


@register_tool(name="json_parse", description="Parse JSON string", category="data")
def json_parse(json_str: str) -> Any:
    """Parse a JSON string."""
    trace_event("tool.json_parse")
    return json.loads(json_str)


@register_tool(name="json_stringify", description="Convert object to JSON string", category="data")
def json_stringify(obj: Any, indent: int = 2) -> str:
    """Convert an object to JSON string."""
    trace_event("tool.json_stringify")
    return json.dumps(obj, indent=indent, default=str)


@register_tool(name="current_time", description="Get current timestamp", category="utility")
def current_time(format: str = "iso") -> str:
    """Get current time in specified format."""
    from datetime import datetime
    trace_event("tool.current_time")
    
    now = datetime.now()
    if format == "iso":
        return now.isoformat()
    elif format == "unix":
        return str(int(now.timestamp()))
    else:
        return now.strftime(format)


@register_tool(name="calculate", description="Evaluate a mathematical expression", category="utility")
def calculate(expression: str) -> float:
    """Safely evaluate a mathematical expression."""
    import ast
    import operator
    trace_event("tool.calculate", expression=expression)
    
    # Safe evaluation using AST
    allowed_operators = {
        ast.Add: operator.add,
        ast.Sub: operator.sub,
        ast.Mult: operator.mul,
        ast.Div: operator.truediv,
        ast.Pow: operator.pow,
        ast.USub: operator.neg,
        ast.UAdd: operator.pos,
    }
    
    def eval_node(node):
        if isinstance(node, ast.Constant):
            return node.value
        elif isinstance(node, ast.BinOp):
            left = eval_node(node.left)
            right = eval_node(node.right)
            op_func = allowed_operators.get(type(node.op))
            if not op_func:
                raise ValueError(f"Unsupported operator: {type(node.op)}")
            return op_func(left, right)
        elif isinstance(node, ast.UnaryOp):
            operand = eval_node(node.operand)
            op_func = allowed_operators.get(type(node.op))
            if not op_func:
                raise ValueError(f"Unsupported unary operator: {type(node.op)}")
            return op_func(operand)
        else:
            raise ValueError(f"Unsupported expression: {type(node)}")
    
    tree = ast.parse(expression, mode="eval")
    return eval_node(tree.body)


def register_builtin_tools(registry: ToolRegistry) -> None:
    """Register all built-in tools with a registry."""
    # The @register_tool decorator already registers with global registry
    # This function ensures they're also in the provided registry
    import inspect
    from ..tools.registry import get_tool_registry
    
    global_registry = get_tool_registry()
    for name, tool in global_registry._tools.items():
        if name not in registry._tools:
            registry.register(tool)


__all__ = [
    "read_file",
    "write_file",
    "list_files",
    "run_command",
    "http_get",
    "http_post",
    "json_parse",
    "json_stringify",
    "current_time",
    "calculate",
    "register_builtin_tools",
    "set_approval_callback",
    "set_workspace_root",
]