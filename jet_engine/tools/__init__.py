"""JET ENGINE tools framework.

Provides tool registration, execution, and built-in tools.

Hermes-derived implementations (Phase 1 extraction):
- HermesToolExecutor: Adapted from agent/tool_executor.py + agent/inline_tool_executors.py
- HermesToolGuardrails: Adapted from agent/tool_guardrails.py
Original implementations preserved for backward compatibility.
"""

from __future__ import annotations

from .dispatch import ToolDispatcher, dispatch_tool

# Backward compatibility aliases (original JET implementations)
from .executor import ToolExecutor as JETToolExecutor
from .executor import ToolResult as JETToolResult
from .executor import execute_tool as jet_execute_tool
from .guardrails import PolicyAction as JETPolicyAction
from .guardrails import ToolGuardrails as JETToolGuardrails
from .guardrails import ToolPolicy as JETToolPolicy
from .guardrails import create_default_guardrails as create_default_jet_guardrails
from .hermes_executor import HermesToolExecutor, ToolResult, execute_tool
from .hermes_guardrails import (
    HermesToolCallGuardrailController,
    HermesToolGuardrails,
    IdenticalCallObservation,
    LoopCapConfig,
    PolicyAction,
    ToolCallGuardrailConfig,
    ToolCallSignature,
    ToolGuardrailDecision,
    ToolPolicy,
    append_toolguard_guidance,
    classify_tool_failure,
    create_default_hermes_guardrails,
    toolguard_synthetic_result,
)
from .registry import ToolDefinition, ToolParameter, ToolRegistry, get_tool_registry, register_tool

# Primary exports: Hermes-derived implementations
# Also provide aliases for backward compatibility
ToolExecutor = HermesToolExecutor
ToolGuardrails = HermesToolGuardrails
# ToolPolicy and PolicyAction are already imported from hermes_guardrails above
create_default_guardrails = create_default_hermes_guardrails

# MCP integration
# Import built-in tools to register them
from . import builtin
from .mcp import (
    APIKeyAuth,
    AuthConfig,
    BearerTokenAuth,
    CertificateAuth,
    HTTPTransport,
    MCPAuth,
    MCPClient,
    MCPHealthMonitor,
    MCPHealthState,
    MCPPrompt,
    MCPRegistry,
    MCPResource,
    MCPServerConfig,
    MCPServerInfo,
    MCPTool,
    MCPTransport,
    MCPTransportType,
    OAuth2Auth,
    SSETransport,
    StdioTransport,
    create_auth_from_config,
    create_mcp_health_monitor,
    create_mcp_registry,
    get_mcp_registry,
)

__all__ = [
    "ToolRegistry",
    "ToolDefinition",
    "ToolParameter",
    "get_tool_registry",
    "register_tool",
    # Hermes-derived (primary)
    "HermesToolExecutor",
    "ToolExecutor",  # Backward compatibility alias
    "ToolResult",
    "execute_tool",
    "HermesToolGuardrails",
    "HermesToolCallGuardrailController",
    "ToolPolicy",
    "ToolCallGuardrailConfig",
    "LoopCapConfig",
    "ToolGuardrailDecision",
    "IdenticalCallObservation",
    "ToolCallSignature",
    "create_default_hermes_guardrails",
    "classify_tool_failure",
    "toolguard_synthetic_result",
    "append_toolguard_guidance",
    # Backward compatibility (original JET)
    "JETToolExecutor",
    "JETToolResult",
    "jet_execute_tool",
    "JETToolGuardrails",
    "JETToolPolicy",
    "PolicyAction",
    "create_default_jet_guardrails",
    # Dispatch
    "ToolDispatcher",
    "dispatch_tool",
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
