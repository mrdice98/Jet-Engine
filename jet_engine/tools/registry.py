"""JET ENGINE tool registry.

Manages tool definitions and registration.
"""

from __future__ import annotations

import inspect
from dataclasses import dataclass, field
from typing import Any, Callable, Optional, get_type_hints

from ..providers import ToolDefinition as ProviderToolDefinition
from ..telemetry import trace_event


@dataclass
class ToolParameter:
    """Tool parameter definition."""

    name: str
    type: str
    description: str
    required: bool = True
    default: Any = None
    enum: Optional[list[Any]] = None


@dataclass
class ToolDefinition:
    """Tool definition with metadata."""

    name: str
    description: str
    function: Callable
    parameters: list[ToolParameter] = field(default_factory=list)
    returns: str = "any"
    category: str = "general"
    tags: list[str] = field(default_factory=list)
    enabled: bool = True
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_provider_definition(self) -> ProviderToolDefinition:
        """Convert to provider tool definition."""
        properties = {}
        required = []

        for param in self.parameters:
            prop = {
                "type": param.type,
                "description": param.description,
            }
            if param.enum:
                prop["enum"] = param.enum
            if param.default is not None:
                prop["default"] = param.default

            properties[param.name] = prop
            if param.required:
                required.append(param.name)

        return ProviderToolDefinition(
            name=self.name,
            description=self.description,
            parameters={
                "type": "object",
                "properties": properties,
                "required": required,
            },
        )

    @classmethod
    def from_function(
        cls,
        func: Callable,
        name: Optional[str] = None,
        description: Optional[str] = None,
        category: str = "general",
        tags: Optional[list[str]] = None,
    ) -> ToolDefinition:
        """Create tool definition from a function."""
        sig = inspect.signature(func)
        type_hints = get_type_hints(func)

        # Get function name and description
        tool_name = name or func.__name__
        tool_description = description or (func.__doc__ or "").strip()

        # Extract parameters
        parameters = []
        for param_name, param in sig.parameters.items():
            if param_name in ("self", "cls"):
                continue

            param_type = type_hints.get(param_name, Any)
            type_str = _type_to_json_schema(param_type)

            param_def = ToolParameter(
                name=param_name,
                type=type_str,
                description=f"Parameter {param_name}",
                required=param.default == inspect.Parameter.empty,
                default=param.default if param.default != inspect.Parameter.empty else None,
            )
            parameters.append(param_def)

        return cls(
            name=tool_name,
            description=tool_description,
            function=func,
            parameters=parameters,
            category=category,
            tags=tags or [],
        )


def _type_to_json_schema(type_hint: Any) -> str:
    """Convert Python type hint to JSON schema type."""
    if type_hint is str:
        return "string"
    elif type_hint is int:
        return "integer"
    elif type_hint is float:
        return "number"
    elif type_hint is bool:
        return "boolean"
    elif type_hint is list or getattr(type_hint, "__origin__", None) is list:
        return "array"
    elif type_hint is dict or getattr(type_hint, "__origin__", None) is dict:
        return "object"
    else:
        return "string"


class ToolRegistry:
    """Registry for managing tools."""

    def __init__(self):
        self._tools: dict[str, ToolDefinition] = {}
        self._categories: dict[str, list[str]] = {}

    def register(self, tool: ToolDefinition) -> None:
        """Register a tool."""
        self._tools[tool.name] = tool
        if tool.category not in self._categories:
            self._categories[tool.category] = []
        if tool.name not in self._categories[tool.category]:
            self._categories[tool.category].append(tool.name)
        trace_event("tool.registered", tool_name=tool.name, category=tool.category)

    def register_function(
        self,
        func: Callable,
        name: Optional[str] = None,
        description: Optional[str] = None,
        category: str = "general",
        tags: Optional[list[str]] = None,
    ) -> ToolDefinition:
        """Register a function as a tool."""
        tool = ToolDefinition.from_function(func, name, description, category, tags)
        self.register(tool)
        return tool

    def unregister(self, name: str) -> bool:
        """Unregister a tool."""
        if name in self._tools:
            tool = self._tools[name]
            del self._tools[name]
            if tool.category in self._categories:
                self._categories[tool.category] = [
                    t for t in self._categories[tool.category] if t != name
                ]
            trace_event("tool.unregistered", tool_name=name)
            return True
        return False

    def get(self, name: str) -> Optional[ToolDefinition]:
        """Get a tool by name."""
        return self._tools.get(name)

    def get_tool_definitions(self) -> list[ProviderToolDefinition]:
        """Get all enabled tool definitions for providers."""
        return [
            tool.to_provider_definition()
            for tool in self._tools.values()
            if tool.enabled
        ]

    def list_tools(
        self,
        category: Optional[str] = None,
        enabled_only: bool = True,
    ) -> list[ToolDefinition]:
        """List all tools."""
        tools = list(self._tools.values())
        if category:
            tools = [t for t in tools if t.category == category]
        if enabled_only:
            tools = [t for t in tools if t.enabled]
        return tools

    def list_categories(self) -> list[str]:
        """List all categories."""
        return list(self._categories.keys())

    def enable(self, name: str) -> bool:
        """Enable a tool."""
        tool = self._tools.get(name)
        if tool:
            tool.enabled = True
            return True
        return False

    def disable(self, name: str) -> bool:
        """Disable a tool."""
        tool = self._tools.get(name)
        if tool:
            tool.enabled = False
            return True
        return False

    def clear(self) -> None:
        """Clear all tools."""
        self._tools.clear()
        self._categories.clear()


# Global registry
_tool_registry: Optional[ToolRegistry] = None


def get_tool_registry() -> ToolRegistry:
    """Get the global tool registry."""
    global _tool_registry
    if _tool_registry is None:
        _tool_registry = ToolRegistry()
        _register_builtin_tools(_tool_registry)
    return _tool_registry


def register_tool(
    func: Callable = None,
    *,
    name: Optional[str] = None,
    description: Optional[str] = None,
    category: str = "general",
    tags: Optional[list[str]] = None,
) -> Callable:
    """Decorator to register a function as a tool."""

    def decorator(f: Callable) -> Callable:
        registry = get_tool_registry()
        registry.register_function(f, name, description, category, tags)
        return f

    if func is None:
        return decorator
    return decorator(func)


def _register_builtin_tools(registry: ToolRegistry) -> None:
    """Register built-in tools."""
    # These will be imported from builtin module
    pass


__all__ = [
    "ToolParameter",
    "ToolDefinition",
    "ToolRegistry",
    "get_tool_registry",
    "register_tool",
]