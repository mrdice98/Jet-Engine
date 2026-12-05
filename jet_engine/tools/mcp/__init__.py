"""MCP (Model Context Protocol) integration for JET ENGINE."""

from .client import (
    MCPClient,
    MCPServerInfo,
    MCPTool,
    MCPResource,
    MCPPrompt,
    MCPTransportType,
    create_transport,
)

from .transport import (
    MCPTransport,
    StdioTransport,
    SSETransport,
    HTTPTransport,
)

from .auth import (
    MCPAuth,
    AuthConfig,
    BearerTokenAuth,
    APIKeyAuth,
    OAuth2Auth,
    CertificateAuth,
    create_auth_from_config,
)

from .registry import (
    MCPRegistry,
    MCPServerConfig,
    create_mcp_registry,
    get_mcp_registry,
)

from .health import (
    MCPHealthMonitor,
    MCPHealthState,
    create_mcp_health_monitor,
)

__all__ = [
    # Client
    "MCPClient",
    "MCPServerInfo",
    "MCPTool",
    "MCPResource",
    "MCPPrompt",
    "MCPTransportType",
    "create_transport",
    # Transport
    "MCPTransport",
    "StdioTransport",
    "SSETransport",
    "HTTPTransport",
    # Auth
    "MCPAuth",
    "AuthConfig",
    "BearerTokenAuth",
    "APIKeyAuth",
    "OAuth2Auth",
    "CertificateAuth",
    "create_auth_from_config",
    # Registry
    "MCPRegistry",
    "MCPServerConfig",
    "create_mcp_registry",
    "get_mcp_registry",
    # Health
    "MCPHealthMonitor",
    "MCPHealthState",
    "create_mcp_health_monitor",
]