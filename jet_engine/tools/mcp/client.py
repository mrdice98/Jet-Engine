"""MCP Client - Model Context Protocol client implementation."""

from __future__ import annotations

import asyncio
import json
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any, AsyncIterator, Callable, Optional

from ...telemetry import trace_event


class MCPTransportType(Enum):
    """MCP transport types."""
    STDIO = "stdio"
    SSE = "sse"
    HTTP = "http"


@dataclass
class MCPServerInfo:
    """Information about an MCP server."""
    name: str
    transport: MCPTransportType
    command: Optional[str] = None  # For stdio
    args: list[str] = field(default_factory=list)
    url: Optional[str] = None  # For SSE/HTTP
    headers: dict[str, str] = field(default_factory=dict)
    env: dict[str, str] = field(default_factory=dict)
    capabilities: dict[str, Any] = field(default_factory=dict)
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class MCPTool:
    """An MCP tool."""
    name: str
    description: str
    input_schema: dict[str, Any]
    server_name: str
    
    def to_tool_definition(self) -> dict[str, Any]:
        """Convert to standard tool definition format."""
        return {
            "name": self.name,
            "description": self.description,
            "parameters": self.input_schema,
        }


@dataclass
class MCPResource:
    """An MCP resource."""
    uri: str
    name: str
    description: Optional[str] = None
    mime_type: Optional[str] = None
    server_name: str = ""


@dataclass
class MCPPrompt:
    """An MCP prompt template."""
    name: str
    description: str
    arguments: list[dict[str, Any]] = field(default_factory=list)
    server_name: str = ""


class MCPClient:
    """MCP Client for connecting to MCP servers."""
    
    def __init__(
        self,
        server_info: MCPServerInfo,
        auth: Optional["MCPAuth"] = None,
    ):
        self.server_info = server_info
        self.auth = auth
        self._transport: Optional["MCPTransport"] = None
        self._session_id: Optional[str] = None
        self._capabilities: dict[str, Any] = {}
        self._tools: list[MCPTool] = []
        self._resources: list[MCPResource] = []
        self._prompts: list[MCPPrompt] = []
        self._connected = False
        self._message_id = 0
        self._pending_requests: dict[str, asyncio.Future] = {}
        self._notification_handlers: list[Callable] = []
    
    async def connect(self) -> None:
        """Connect to the MCP server."""
        if self._connected:
            return
        
        # Create transport based on type
        self._transport = create_transport(self.server_info)
        await self._transport.connect()
        
        # Initialize session
        await self._initialize()
        
        # Start message reader
        asyncio.create_task(self._read_messages())
        
        self._connected = True
        trace_event("mcp_connected", server=self.server_info.name)
    
    async def _initialize(self) -> None:
        """Initialize MCP session."""
        self._session_id = str(uuid.uuid4())
        
        init_request = {
            "jsonrpc": "2.0",
            "id": self._next_id(),
            "method": "initialize",
            "params": {
                "protocolVersion": "2024-11-05",
                "capabilities": {
                    "tools": {},
                    "resources": {},
                    "prompts": {},
                },
                "clientInfo": {
                    "name": "jet-engine",
                    "version": "0.2.0",
                },
            },
        }
        
        response = await self._send_request(init_request)
        if "result" in response:
            self._capabilities = response["result"].get("capabilities", {})
        
        # Send initialized notification
        await self._send_notification({
            "jsonrpc": "2.0",
            "method": "notifications/initialized",
        })
        
        # Discover tools, resources, prompts
        await self._discover_capabilities()
    
    async def _discover_capabilities(self) -> None:
        """Discover tools, resources, and prompts."""
        # Tools
        if self._capabilities.get("tools"):
            tools_response = await self._send_request({
                "jsonrpc": "2.0",
                "id": self._next_id(),
                "method": "tools/list",
            })
            if "result" in tools_response:
                for tool_data in tools_response["result"].get("tools", []):
                    tool = MCPTool(
                        name=tool_data["name"],
                        description=tool_data.get("description", ""),
                        input_schema=tool_data.get("inputSchema", {}),
                        server_name=self.server_info.name,
                    )
                    self._tools.append(tool)
        
        # Resources
        if self._capabilities.get("resources"):
            resources_response = await self._send_request({
                "jsonrpc": "2.0",
                "id": self._next_id(),
                "method": "resources/list",
            })
            if "result" in resources_response:
                for res_data in resources_response["result"].get("resources", []):
                    resource = MCPResource(
                        uri=res_data["uri"],
                        name=res_data.get("name", ""),
                        description=res_data.get("description"),
                        mime_type=res_data.get("mimeType"),
                        server_name=self.server_info.name,
                    )
                    self._resources.append(resource)
        
        # Prompts
        if self._capabilities.get("prompts"):
            prompts_response = await self._send_request({
                "jsonrpc": "2.0",
                "id": self._next_id(),
                "method": "prompts/list",
            })
            if "result" in prompts_response:
                for prompt_data in prompts_response["result"].get("prompts", []):
                    prompt = MCPPrompt(
                        name=prompt_data["name"],
                        description=prompt_data.get("description", ""),
                        arguments=prompt_data.get("arguments", []),
                        server_name=self.server_info.name,
                    )
                    self._prompts.append(prompt)
    
    def _next_id(self) -> str:
        self._message_id += 1
        return str(self._message_id)
    
    async def _send_request(self, request: dict[str, Any], timeout: float = 30.0) -> dict[str, Any]:
        """Send a request and wait for response."""
        if not self._transport:
            raise RuntimeError("Not connected")
        
        request_id = request.get("id", self._next_id())
        request["id"] = request_id
        
        future = asyncio.get_event_loop().create_future()
        self._pending_requests[request_id] = future
        
        await self._transport.send(json.dumps(request))
        
        try:
            response = await asyncio.wait_for(future, timeout=timeout)
            return response
        except asyncio.TimeoutError:
            del self._pending_requests[request_id]
            raise TimeoutError(f"MCP request {request_id} timed out")
    
    async def _send_notification(self, notification: dict[str, Any]) -> None:
        """Send a notification (no response expected)."""
        if not self._transport:
            raise RuntimeError("Not connected")
        await self._transport.send(json.dumps(notification))
    
    async def _read_messages(self) -> None:
        """Read messages from transport."""
        while self._connected:
            try:
                message = await self._transport.receive()
                if not message:
                    continue
                
                data = json.loads(message)
                
                # Handle response
                if "id" in data and data["id"] in self._pending_requests:
                    future = self._pending_requests.pop(data["id"])
                    if not future.done():
                        future.set_result(data)
                
                # Handle notification
                elif "method" in data and data["method"].startswith("notifications/"):
                    for handler in self._notification_handlers:
                        try:
                            await handler(data)
                        except Exception:
                            pass
                
            except Exception as e:
                trace_event("mcp_read_error", server=self.server_info.name, error=str(e))
                if not self._connected:
                    break
    
    async def call_tool(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        """Call an MCP tool."""
        request = {
            "jsonrpc": "2.0",
            "id": self._next_id(),
            "method": "tools/call",
            "params": {
                "name": name,
                "arguments": arguments,
            },
        }
        
        response = await self._send_request(request)
        
        if "error" in response:
            raise RuntimeError(f"MCP tool error: {response['error']}")
        
        return response.get("result", {})
    
    async def read_resource(self, uri: str) -> dict[str, Any]:
        """Read an MCP resource."""
        request = {
            "jsonrpc": "2.0",
            "id": self._next_id(),
            "method": "resources/read",
            "params": {"uri": uri},
        }
        
        response = await self._send_request(request)
        
        if "error" in response:
            raise RuntimeError(f"MCP resource error: {response['error']}")
        
        return response.get("result", {})
    
    async def get_prompt(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        """Get an MCP prompt."""
        request = {
            "jsonrpc": "2.0",
            "id": self._next_id(),
            "method": "prompts/get",
            "params": {
                "name": name,
                "arguments": arguments,
            },
        }
        
        response = await self._send_request(request)
        
        if "error" in response:
            raise RuntimeError(f"MCP prompt error: {response['error']}")
        
        return response.get("result", {})
    
    def get_tools(self) -> list[MCPTool]:
        """Get available tools."""
        return self._tools.copy()
    
    def get_resources(self) -> list[MCPResource]:
        """Get available resources."""
        return self._resources.copy()
    
    def get_prompts(self) -> list[MCPPrompt]:
        """Get available prompts."""
        return self._prompts.copy()
    
    def add_notification_handler(self, handler: Callable) -> None:
        """Add a notification handler."""
        self._notification_handlers.append(handler)
    
    async def close(self) -> None:
        """Close the connection."""
        self._connected = False
        if self._transport:
            await self._transport.close()
            self._transport = None
        
        # Cancel pending requests
        for future in self._pending_requests.values():
            if not future.done():
                future.set_exception(RuntimeError("Connection closed"))
        self._pending_requests.clear()
        
        trace_event("mcp_disconnected", server=self.server_info.name)
    
    @property
    def is_connected(self) -> bool:
        return self._connected
    
    @property
    def server_name(self) -> str:
        return self.server_info.name


def create_transport(server_info: MCPServerInfo) -> "MCPTransport":
    """Factory to create transport based on server info."""
    from .transport import StdioTransport, SSETransport, HTTPTransport
    
    if server_info.transport == MCPTransportType.STDIO:
        return StdioTransport(server_info.command, server_info.args, server_info.env)
    elif server_info.transport == MCPTransportType.SSE:
        return SSETransport(server_info.url, server_info.headers)
    elif server_info.transport == MCPTransportType.HTTP:
        return HTTPTransport(server_info.url, server_info.headers)
    else:
        raise ValueError(f"Unknown transport type: {server_info.transport}")