"""MCP (Model Context Protocol) integration for JET ENGINE."""

from .auth import (
    APIKeyAuth,
    AuthConfig,
    BearerTokenAuth,
    CertificateAuth,
    MCPAuth,
    OAuth2Auth,
    create_auth_from_config,
)
from .client import (
    MCPClient,
    MCPPrompt,
    MCPResource,
    MCPServerInfo,
    MCPTool,
    MCPTransportType,
    create_transport,
)
from .health import (
    MCPHealthMonitor,
    MCPHealthState,
    create_mcp_health_monitor,
)
from .registry import (
    MCPRegistry,
    MCPServerConfig,
    create_mcp_registry,
    get_mcp_registry,
)
from .transport import (
    HTTPTransport,
    MCPTransport,
    SSETransport,
    StdioTransport,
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
