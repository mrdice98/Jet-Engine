"""MCP Registry - Manages MCP server connections and tool discovery."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Optional

from .client import MCPClient, MCPServerInfo, MCPTool, MCPTransportType
from .auth import MCPAuth, create_auth_from_config, AuthConfig
from .health import MCPHealthMonitor
from ..registry import ToolRegistry, ToolDefinition
from ...telemetry import trace_event


@dataclass
class MCPServerConfig:
    """Configuration for an MCP server."""
    name: str
    transport: str  # stdio, sse, http
    command: Optional[str] = None
    args: list[str] = field(default_factory=list)
    url: Optional[str] = None
    headers: dict[str, str] = field(default_factory=dict)
    env: dict[str, str] = field(default_factory=dict)
    auth: Optional[AuthConfig] = None
    enabled: bool = True
    auto_connect: bool = True
    metadata: dict[str, Any] = field(default_factory=dict)


class MCPRegistry:
    """Registry for managing MCP servers and their tools."""
    
    def __init__(self, tool_registry: Optional[ToolRegistry] = None):
        self.tool_registry = tool_registry or ToolRegistry()
        self._servers: dict[str, MCPServerConfig] = {}
        self._clients: dict[str, MCPClient] = {}
        self._health_monitor: Optional[MCPHealthMonitor] = None
        self._auto_connect = True
    
    def register_server(self, config: MCPServerConfig) -> None:
        """Register an MCP server."""
        self._servers[config.name] = config
        trace_event("mcp_server_registered", name=config.name, transport=config.transport)
    
    def unregister_server(self, name: str) -> bool:
        """Unregister an MCP server."""
        if name in self._servers:
            del self._servers[name]
            # Disconnect if connected
            if name in self._clients:
                asyncio.create_task(self._disconnect_server(name))
            trace_event("mcp_server_unregistered", name=name)
            return True
        return False
    
    def get_server_config(self, name: str) -> Optional[MCPServerConfig]:
        """Get server configuration."""
        return self._servers.get(name)
    
    def list_servers(self) -> list[MCPServerConfig]:
        """List all registered servers."""
        return list(self._servers.values())
    
    def set_tool_registry(self, registry: ToolRegistry) -> None:
        """Set the tool registry to register MCP tools into."""
        self.tool_registry = registry
    
    def set_health_monitor(self, monitor: MCPHealthMonitor) -> None:
        self._health_monitor = monitor
    
    async def connect_server(self, name: str) -> Optional[MCPClient]:
        """Connect to an MCP server."""
        config = self._servers.get(name)
        if not config:
            return None
        
        if not config.enabled:
            trace_event("mcp_server_disabled", name=name)
            return None
        
        if name in self._clients:
            client = self._clients[name]
            if client.is_connected:
                return client
            # Reconnect
            await client.close()
        
        # Create server info
        transport_type = MCPTransportType(config.transport.lower())
        server_info = MCPServerInfo(
            name=config.name,
            transport=transport_type,
            command=config.command,
            args=config.args,
            url=config.url,
            headers=config.headers,
            env=config.env,
        )
        
        # Create auth if configured
        auth = None
        if config.auth:
            auth = create_auth_from_config(config.auth)
        
        # Create and connect client
        client = MCPClient(server_info, auth)
        try:
            await client.connect()
            self._clients[name] = client
            
            # Register tools with tool registry
            await self._register_server_tools(name, client)
            
            # Start health monitoring
            if self._health_monitor:
                await self._health_monitor.start_monitoring(name, client)
            
            trace_event("mcp_server_connected", name=name, tools=len(client.get_tools()))
            return client
            
        except Exception as e:
            trace_event("mcp_connection_failed", name=name, error=str(e))
            return None
    
    async def _register_server_tools(self, server_name: str, client: MCPClient) -> None:
        """Register MCP tools with the tool registry."""
        for tool in client.get_tools():
            # Create tool definition with server prefix
            tool_def = ToolDefinition(
                name=f"mcp_{server_name}_{tool.name}",
                description=f"[MCP:{server_name}] {tool.description}",
                parameters=tool.input_schema,
            )
            
            # Register with executor that calls MCP
            async def mcp_executor(args, tool_name=tool.name, server=server_name):
                client = self._clients.get(server)
                if not client or not client.is_connected:
                    raise RuntimeError(f"MCP server {server} not connected")
                return await client.call_tool(tool_name, args)
            
            self.tool_registry.register_tool(tool_def, mcp_executor)
    
    async def _disconnect_server(self, name: str) -> None:
        """Disconnect from an MCP server."""
        client = self._clients.pop(name, None)
        if client:
            await client.close()
            
            # Unregister tools
            # Note: ToolRegistry doesn't have unregister, so we'd need to handle this
            # For now, tools remain registered but will fail if called
            
            if self._health_monitor:
                await self._health_monitor.stop_monitoring(name)
            
            trace_event("mcp_server_disconnected", name=name)
    
    async def disconnect_all(self) -> None:
        """Disconnect from all servers."""
        for name in list(self._clients.keys()):
            await self._disconnect_server(name)
    
    async def call_tool(self, server_name: str, tool_name: str, arguments: dict[str, Any]) -> Any:
        """Call a tool on a specific MCP server."""
        client = self._clients.get(server_name)
        if not client:
            # Try to connect
            client = await self.connect_server(server_name)
            if not client:
                raise RuntimeError(f"MCP server {server_name} not available")
        
        if not client.is_connected:
            raise RuntimeError(f"MCP server {server_name} not connected")
        
        return await client.call_tool(tool_name, arguments)
    
    def get_server_tools(self, server_name: str) -> list[MCPTool]:
        """Get tools from a specific server."""
        client = self._clients.get(server_name)
        if client:
            return client.get_tools()
        return []
    
    def get_all_tools(self) -> dict[str, list[MCPTool]]:
        """Get tools from all connected servers."""
        return {name: client.get_tools() for name, client in self._clients.items()}
    
    def get_server_resources(self, server_name: str) -> list:
        """Get resources from a specific server."""
        client = self._clients.get(server_name)
        if client:
            return client.get_resources()
        return []
    
    def get_server_prompts(self, server_name: str) -> list:
        """Get prompts from a specific server."""
        client = self._clients.get(server_name)
        if client:
            return client.get_prompts()
        return []
    
    def is_connected(self, server_name: str) -> bool:
        """Check if a server is connected."""
        client = self._clients.get(server_name)
        return client is not None and client.is_connected
    
    def get_connection_status(self) -> dict[str, dict[str, Any]]:
        """Get connection status for all servers."""
        status = {}
        for name, config in self._servers.items():
            client = self._clients.get(name)
            status[name] = {
                "configured": True,
                "enabled": config.enabled,
                "connected": client is not None and client.is_connected,
                "transport": config.transport,
                "tools_count": len(client.get_tools()) if client else 0,
            }
        return status
    
    async def auto_connect_all(self) -> dict[str, bool]:
        """Connect to all servers with auto_connect enabled."""
        results = {}
        for name, config in self._servers.items():
            if config.auto_connect and config.enabled:
                client = await self.connect_server(name)
                results[name] = client is not None
            else:
                results[name] = False
        return results


async def create_mcp_registry(
    tool_registry: Optional[ToolRegistry] = None,
    health_monitor: Optional[MCPHealthMonitor] = None,
) -> MCPRegistry:
    """Factory to create MCP registry."""
    registry = MCPRegistry(tool_registry)
    if health_monitor:
        registry.set_health_monitor(health_monitor)
    return registry


# Global registry
_mcp_registry: Optional[MCPRegistry] = None


def get_mcp_registry() -> MCPRegistry:
    """Get the global MCP registry."""
    global _mcp_registry
    if _mcp_registry is None:
        _mcp_registry = MCPRegistry()
    return _mcp_registry