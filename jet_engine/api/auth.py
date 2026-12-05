"""JET ENGINE API Authentication.

Provides API key authentication with key generation, validation, rotation, and revocation.
"""

from __future__ import annotations

import hashlib
import secrets
import time
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Set
from threading import Lock

from ..telemetry import get_logger, trace_event


logger = get_logger(__name__)


@dataclass
class APIKey:
    """Represents an API key with metadata."""
    
    key_hash: str  # SHA256 hash of the key
    name: str
    created_at: float
    expires_at: Optional[float] = None
    revoked: bool = False
    last_used: Optional[float] = None
    usage_count: int = 0
    scopes: Set[str] = field(default_factory=set)
    metadata: Dict[str, str] = field(default_factory=dict)


class APIKeyManager:
    """Manages API keys with generation, validation, rotation, and revocation."""
    
    def __init__(self):
        self._keys: Dict[str, APIKey] = {}  # key_hash -> APIKey
        self._key_to_name: Dict[str, str] = {}  # key_hash -> name (for lookups)
        self._lock = Lock()
    
    def generate_key(
        self,
        name: str,
        expires_in: Optional[int] = None,
        scopes: Optional[List[str]] = None,
        metadata: Optional[Dict[str, str]] = None,
    ) -> str:
        """Generate a new API key.
        
        Args:
            name: Human-readable name for the key
            expires_in: Optional expiration time in seconds
            scopes: Optional list of permission scopes
            metadata: Optional additional metadata
            
        Returns:
            The plaintext API key (only shown once)
        """
        # Generate a secure random key
        raw_key = f"jet_{secrets.token_urlsafe(32)}"
        key_hash = self._hash_key(raw_key)
        
        now = time.time()
        expires_at = now + expires_in if expires_in else None
        
        api_key = APIKey(
            key_hash=key_hash,
            name=name,
            created_at=now,
            expires_at=expires_at,
            scopes=set(scopes) if scopes else set(),
            metadata=metadata or {},
        )
        
        with self._lock:
            self._keys[key_hash] = api_key
            self._key_to_name[key_hash] = name
        
        logger.info(f"Generated API key: {name}")
        trace_event("api_key.generated", name=name, expires_at=expires_at)
        
        return raw_key
    
    def validate_key(self, raw_key: str) -> Optional[APIKey]:
        """Validate an API key and return its metadata if valid.
        
        Args:
            raw_key: The plaintext API key to validate
            
        Returns:
            APIKey metadata if valid, None otherwise
        """
        key_hash = self._hash_key(raw_key)
        
        with self._lock:
            api_key = self._keys.get(key_hash)
            
            if not api_key:
                trace_event("api_key.invalid", key_hash=key_hash[:8])
                return None
            
            if api_key.revoked:
                trace_event("api_key.revoked", name=api_key.name)
                return None
            
            if api_key.expires_at and time.time() > api_key.expires_at:
                trace_event("api_key.expired", name=api_key.name)
                return None
            
            # Update usage stats
            api_key.last_used = time.time()
            api_key.usage_count += 1
            
            trace_event("api_key.validated", name=api_key.name)
            return api_key
    
    def revoke_key(self, raw_key: str) -> bool:
        """Revoke an API key.
        
        Args:
            raw_key: The plaintext API key to revoke
            
        Returns:
            True if key was found and revoked, False otherwise
        """
        key_hash = self._hash_key(raw_key)
        
        with self._lock:
            api_key = self._keys.get(key_hash)
            if not api_key:
                return False
            
            api_key.revoked = True
            logger.info(f"Revoked API key: {api_key.name}")
            trace_event("api_key.revoked", name=api_key.name)
            return True
    
    def revoke_key_by_name(self, name: str) -> bool:
        """Revoke an API key by its name.
        
        Args:
            name: The name of the key to revoke
            
        Returns:
            True if key was found and revoked, False otherwise
        """
        with self._lock:
            for key_hash, api_key in self._keys.items():
                if api_key.name == name:
                    api_key.revoked = True
                    logger.info(f"Revoked API key: {name}")
                    trace_event("api_key.revoked", name=name)
                    return True
        return False
    
    def rotate_key(self, raw_key: str, expires_in: Optional[int] = None) -> Optional[str]:
        """Rotate an API key - revoke old and generate new one with same name/scopes.
        
        Args:
            raw_key: The current plaintext API key
            expires_in: Optional new expiration time in seconds
            
        Returns:
            New plaintext API key if successful, None otherwise
        """
        key_hash = self._hash_key(raw_key)
        
        with self._lock:
            api_key = self._keys.get(key_hash)
            if not api_key or api_key.revoked:
                return None
            
            # Capture current properties
            name = api_key.name
            scopes = api_key.scopes
            metadata = api_key.metadata
            
            # Revoke old key
            api_key.revoked = True
        
        # Generate new key with same properties
        return self.generate_key(
            name=name,
            expires_in=expires_in,
            scopes=list(scopes),
            metadata=metadata,
        )
    
    def list_keys(self, include_revoked: bool = False) -> List[Dict[str, any]]:
        """List all API keys (without exposing the actual keys).
        
        Args:
            include_revoked: Whether to include revoked keys
            
        Returns:
            List of key metadata
        """
        with self._lock:
            result = []
            for key_hash, api_key in self._keys.items():
                if api_key.revoked and not include_revoked:
                    continue
                result.append({
                    "name": api_key.name,
                    "created_at": api_key.created_at,
                    "expires_at": api_key.expires_at,
                    "revoked": api_key.revoked,
                    "last_used": api_key.last_used,
                    "usage_count": api_key.usage_count,
                    "scopes": list(api_key.scopes),
                    "metadata": api_key.metadata,
                })
            return result
    
    def get_key_info(self, raw_key: str) -> Optional[Dict[str, any]]:
        """Get information about a specific key.
        
        Args:
            raw_key: The plaintext API key
            
        Returns:
            Key metadata if found, None otherwise
        """
        key_hash = self._hash_key(raw_key)
        
        with self._lock:
            api_key = self._keys.get(key_hash)
            if not api_key:
                return None
            
            return {
                "name": api_key.name,
                "created_at": api_key.created_at,
                "expires_at": api_key.expires_at,
                "revoked": api_key.revoked,
                "last_used": api_key.last_used,
                "usage_count": api_key.usage_count,
                "scopes": list(api_key.scopes),
                "metadata": api_key.metadata,
            }
    
    def cleanup_expired(self) -> int:
        """Remove expired and revoked keys from storage.
        
        Returns:
            Number of keys removed
        """
        now = time.time()
        removed = 0
        
        with self._lock:
            to_remove = []
            for key_hash, api_key in self._keys.items():
                if api_key.revoked or (api_key.expires_at and now > api_key.expires_at):
                    to_remove.append(key_hash)
            
            for key_hash in to_remove:
                name = self._keys[key_hash].name
                del self._keys[key_hash]
                del self._key_to_name[key_hash]
                removed += 1
                logger.info(f"Cleaned up API key: {name}")
        
        return removed
    
    @staticmethod
    def _hash_key(raw_key: str) -> str:
        """Hash an API key using SHA256."""
        return hashlib.sha256(raw_key.encode()).hexdigest()


# Global key manager instance
_key_manager: Optional[APIKeyManager] = None


def get_key_manager() -> APIKeyManager:
    """Get the global API key manager."""
    global _key_manager
    if _key_manager is None:
        _key_manager = APIKeyManager()
    return _key_manager


def set_key_manager(manager: APIKeyManager) -> None:
    """Set the global API key manager (for testing)."""
    global _key_manager
    _key_manager = manager