"""JET ENGINE tools framework.

Provides tool registration, execution, and built-in tools.
"""

from __future__ import annotations

from .registry import ToolRegistry, ToolDefinition, ToolParameter, get_tool_registry, register_tool
from .executor import ToolExecutor, ToolResult, execute_tool
from .dispatch import ToolDispatcher, dispatch_tool
from .guardrails import ToolGuardrails, ToolPolicy, PolicyAction, create_default_guardrails

# MCP integration
from .mcp import (
    MCPClient,
    MCPServerInfo,
    MCPTool,
    MCPResource,
    MCPPrompt,
    MCPTransportType,
    MCPTransport,
    StdioTransport,
    SSETransport,
    HTTPTransport,
    MCPAuth,
    AuthConfig,
    BearerTokenAuth,
    APIKeyAuth,
    OAuth2Auth,
    CertificateAuth,
    create_auth_from_config,
    MCPRegistry,
    MCPServerConfig,
    create_mcp_registry,
    get_mcp_registry,
    MCPHealthMonitor,
    MCPHealthState,
    create_mcp_health_monitor,
)

# Import built-in tools to register them
from . import builtin

__all__ = [
    "ToolRegistry",
    "ToolDefinition",
    "ToolParameter",
    "get_tool_registry",
    "register_tool",
    "ToolExecutor",
    "ToolResult",
    "execute_tool",
    "ToolDispatcher",
    "dispatch_tool",
    "ToolGuardrails",
    "ToolPolicy",
    "PolicyAction",
    "create_default_guardrails",
    # MCP
    "MCPClient",
    "MCPServerInfo",
    "MCPTool",
    "MCPResource",
    "MCPPrompt",
    "MCPTransportType",
    "MCPTransport",
    "StdioTransport",
    "SSETransport",
    "HTTPTransport",
    "MCPAuth",
    "AuthConfig",
    "BearerTokenAuth",
    "APIKeyAuth",
    "OAuth2Auth",
    "CertificateAuth",
    "create_auth_from_config",
    "MCPRegistry",
    "MCPServerConfig",
    "create_mcp_registry",
    "get_mcp_registry",
    "MCPHealthMonitor",
    "MCPHealthState",
    "create_mcp_health_monitor",
]