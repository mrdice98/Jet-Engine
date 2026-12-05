"""MCP Transport - Transport layer implementations for MCP."""

from __future__ import annotations

import asyncio
import json
import subprocess
from abc import ABC, abstractmethod
from typing import Any, AsyncIterator, Optional

import aiohttp


class MCPTransport(ABC):
    """Abstract MCP transport."""
    
    @abstractmethod
    async def connect(self) -> None:
        """Establish connection."""
        pass
    
    @abstractmethod
    async def send(self, message: str) -> None:
        """Send a message."""
        pass
    
    @abstractmethod
    async def receive(self) -> Optional[str]:
        """Receive a message."""
        pass
    
    @abstractmethod
    async def close(self) -> None:
        """Close connection."""
        pass


class StdioTransport(MCPTransport):
    """Stdio transport for local MCP servers."""
    
    def __init__(
        self,
        command: str,
        args: list[str] = None,
        env: dict[str, str] = None,
    ):
        self.command = command
        self.args = args or []
        self.env = env or {}
        self._process: Optional[subprocess.Popen] = None
        self._stdin: Optional[asyncio.StreamWriter] = None
        self._stdout: Optional[asyncio.StreamReader] = None
    
    async def connect(self) -> None:
        # Prepare environment
        import os
        proc_env = os.environ.copy()
        proc_env.update(self.env)
        
        # Start process
        self._process = await asyncio.create_subprocess_exec(
            self.command,
            *self.args,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            env=proc_env,
        )
        
        self._stdin = self._process.stdin
        self._stdout = self._process.stdout
    
    async def send(self, message: str) -> None:
        if not self._stdin:
            raise RuntimeError("Not connected")
        
        data = (message + "\n").encode()
        self._stdin.write(data)
        await self._stdin.drain()
    
    async def receive(self) -> Optional[str]:
        if not self._stdout:
            return None
        
        line = await self._stdout.readline()
        if not line:
            return None
        return line.decode().strip()
    
    async def close(self) -> None:
        if self._process:
            self._process.terminate()
            try:
                await asyncio.wait_for(self._process.wait(), timeout=5.0)
            except asyncio.TimeoutError:
                self._process.kill()
                await self._process.wait()
            self._process = None
        self._stdin = None
        self._stdout = None


class SSETransport(MCPTransport):
    """SSE transport for remote MCP servers."""
    
    def __init__(self, url: str, headers: dict[str, str] = None):
        self.url = url
        self.headers = headers or {}
        self._session: Optional[aiohttp.ClientSession] = None
        self._response: Optional[aiohttp.ClientResponse] = None
        self._queue: asyncio.Queue = asyncio.Queue()
        self._connected = False
    
    async def connect(self) -> None:
        self._session = aiohttp.ClientSession()
        
        # Connect to SSE endpoint
        self._response = await self._session.get(
            self.url,
            headers={
                "Accept": "text/event-stream",
                **self.headers,
            },
        )
        
        if self._response.status != 200:
            raise RuntimeError(f"SSE connection failed: {self._response.status}")
        
        self._connected = True
        asyncio.create_task(self._read_sse())
    
    async def _read_sse(self) -> None:
        """Read SSE events."""
        async for line in self._response.content:
            if not self._connected:
                break
            
            line = line.decode().strip()
            if line.startswith("data: "):
                data = line[6:]
                await self._queue.put(data)
    
    async def send(self, message: str) -> None:
        if not self._session:
            raise RuntimeError("Not connected")
        
        # For SSE, we POST to a separate endpoint
        # This is a simplified implementation
        post_url = self.url.replace("/sse", "/message")
        async with self._session.post(
            post_url,
            json=json.loads(message),
            headers={"Content-Type": "application/json", **self.headers},
        ) as resp:
            if resp.status != 200:
                raise RuntimeError(f"SSE send failed: {resp.status}")
    
    async def receive(self) -> Optional[str]:
        if not self._connected:
            return None
        try:
            return await asyncio.wait_for(self._queue.get(), timeout=1.0)
        except asyncio.TimeoutError:
            return None
    
    async def close(self) -> None:
        self._connected = False
        if self._response:
            self._response.close()
        if self._session:
            await self._session.close()


class HTTPTransport(MCPTransport):
    """HTTP transport for MCP servers."""
    
    def __init__(self, url: str, headers: dict[str, str] = None):
        self.url = url
        self.headers = headers or {}
        self._session: Optional[aiohttp.ClientSession] = None
        self._queue: asyncio.Queue = asyncio.Queue()
        self._connected = False
    
    async def connect(self) -> None:
        self._session = aiohttp.ClientSession()
        self._connected = True
    
    async def send(self, message: str) -> None:
        if not self._session:
            raise RuntimeError("Not connected")
        
        data = json.loads(message)
        async with self._session.post(
            self.url,
            json=data,
            headers={"Content-Type": "application/json", **self.headers},
        ) as resp:
            if resp.status != 200:
                raise RuntimeError(f"HTTP send failed: {resp.status}")
            
            # For HTTP, response comes in the same request
            result = await resp.json()
            await self._queue.put(json.dumps(result))
    
    async def receive(self) -> Optional[str]:
        if not self._connected:
            return None
        try:
            return await asyncio.wait_for(self._queue.get(), timeout=30.0)
        except asyncio.TimeoutError:
            return None
    
    async def close(self) -> None:
        self._connected = False
        if self._session:
            await self._session.close()