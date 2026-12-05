"""MCP Authentication - Authentication for MCP connections."""

from __future__ import annotations

import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any, Optional


@dataclass
class AuthConfig:
    """Authentication configuration."""
    type: str  # bearer, api_key, oauth2, certificate
    credentials: dict[str, str] = field(default_factory=dict)
    metadata: dict[str, Any] = field(default_factory=dict)


class MCPAuth(ABC):
    """Abstract MCP authentication."""
    
    @abstractmethod
    async def get_headers(self) -> dict[str, str]:
        """Get authentication headers for requests."""
        pass
    
    @abstractmethod
    async def authenticate_transport(self, transport) -> None:
        """Authenticate a transport connection."""
        pass
    
    @abstractmethod
    def is_expired(self) -> bool:
        """Check if authentication is expired."""
        pass
    
    @abstractmethod
    async def refresh(self) -> bool:
        """Refresh authentication if needed."""
        pass


class BearerTokenAuth(MCPAuth):
    """Bearer token authentication."""
    
    def __init__(self, token: str, expires_at: Optional[datetime] = None):
        self.token = token
        self.expires_at = expires_at
    
    async def get_headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.token}"}
    
    async def authenticate_transport(self, transport) -> None:
        # For stdio, token might be passed via env
        pass
    
    def is_expired(self) -> bool:
        if self.expires_at:
            return datetime.utcnow() >= self.expires_at
        return False
    
    async def refresh(self) -> bool:
        # Bearer tokens typically can't be refreshed without external help
        return False


class APIKeyAuth(MCPAuth):
    """API key authentication."""
    
    def __init__(self, api_key: str, header_name: str = "X-API-Key"):
        self.api_key = api_key
        self.header_name = header_name
    
    async def get_headers(self) -> dict[str, str]:
        return {self.header_name: self.api_key}
    
    async def authenticate_transport(self, transport) -> None:
        pass
    
    def is_expired(self) -> bool:
        return False
    
    async def refresh(self) -> bool:
        return False


class OAuth2Auth(MCPAuth):
    """OAuth2 authentication with token refresh."""
    
    def __init__(
        self,
        client_id: str,
        client_secret: str,
        token_url: str,
        scope: str = "",
        access_token: Optional[str] = None,
        refresh_token: Optional[str] = None,
        expires_at: Optional[datetime] = None,
    ):
        self.client_id = client_id
        self.client_secret = client_secret
        self.token_url = token_url
        self.scope = scope
        self.access_token = access_token
        self.refresh_token = refresh_token
        self.expires_at = expires_at
    
    async def get_headers(self) -> dict[str, str]:
        if self.is_expired():
            await self.refresh()
        return {"Authorization": f"Bearer {self.access_token}"}
    
    async def authenticate_transport(self, transport) -> None:
        pass
    
    def is_expired(self) -> bool:
        if self.expires_at:
            # Refresh 5 minutes before expiry
            return datetime.utcnow() >= (self.expires_at - timedelta(minutes=5))
        return self.access_token is None
    
    async def refresh(self) -> bool:
        if not self.refresh_token:
            return False
        
        import aiohttp
        
        data = {
            "grant_type": "refresh_token",
            "refresh_token": self.refresh_token,
            "client_id": self.client_id,
            "client_secret": self.client_secret,
        }
        
        if self.scope:
            data["scope"] = self.scope
        
        try:
            async with aiohttp.ClientSession() as session:
                async with session.post(self.token_url, data=data) as resp:
                    if resp.status == 200:
                        token_data = await resp.json()
                        self.access_token = token_data["access_token"]
                        self.refresh_token = token_data.get("refresh_token", self.refresh_token)
                        expires_in = token_data.get("expires_in", 3600)
                        self.expires_at = datetime.utcnow() + timedelta(seconds=expires_in)
                        return True
        except Exception:
            pass
        
        return False


class CertificateAuth(MCPAuth):
    """Certificate-based authentication (mTLS)."""
    
    def __init__(self, cert_path: str, key_path: str, ca_path: Optional[str] = None):
        self.cert_path = cert_path
        self.key_path = key_path
        self.ca_path = ca_path
    
    async def get_headers(self) -> dict[str, str]:
        return {}  # Certificates are handled at transport layer
    
    async def authenticate_transport(self, transport) -> None:
        # For HTTP transports, configure SSL context
        if hasattr(transport, '_session') and transport._session:
            import ssl
            ssl_context = ssl.create_default_context()
            ssl_context.load_cert_chain(self.cert_path, self.key_path)
            if self.ca_path:
                ssl_context.load_verify_locations(self.ca_path)
            # Would need to recreate connector with ssl_context
    
    def is_expired(self) -> bool:
        # Check certificate expiry
        try:
            import ssl
            cert = ssl._ssl._test_decode_cert(self.cert_path)
            not_after = datetime.strptime(cert["notAfter"], "%b %d %H:%M:%S %Y %Z")
            return datetime.utcnow() >= not_after
        except Exception:
            return False
    
    async def refresh(self) -> bool:
        # Certificates can't be refreshed programmatically
        return False


def create_auth_from_config(config: AuthConfig) -> MCPAuth:
    """Factory to create auth from configuration."""
    auth_type = config.type.lower()
    creds = config.credentials
    
    if auth_type == "bearer":
        return BearerTokenAuth(
            token=creds.get("token", ""),
            expires_at=datetime.fromisoformat(creds["expires_at"]) if creds.get("expires_at") else None,
        )
    elif auth_type == "api_key":
        return APIKeyAuth(
            api_key=creds.get("api_key", ""),
            header_name=creds.get("header_name", "X-API-Key"),
        )
    elif auth_type == "oauth2":
        return OAuth2Auth(
            client_id=creds.get("client_id", ""),
            client_secret=creds.get("client_secret", ""),
            token_url=creds.get("token_url", ""),
            scope=creds.get("scope", ""),
            access_token=creds.get("access_token"),
            refresh_token=creds.get("refresh_token"),
            expires_at=datetime.fromisoformat(creds["expires_at"]) if creds.get("expires_at") else None,
        )
    elif auth_type == "certificate":
        return CertificateAuth(
            cert_path=creds.get("cert_path", ""),
            key_path=creds.get("key_path", ""),
            ca_path=creds.get("ca_path"),
        )
    else:
        raise ValueError(f"Unknown auth type: {auth_type}")