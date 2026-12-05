"""Idempotency Key Manager - Ensures operations are executed exactly once."""

from __future__ import annotations

import hashlib
import json
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any, Optional

from ..telemetry import trace_event


@dataclass
class IdempotencyRecord:
    """Record of an idempotent operation."""
    key: str
    operation_hash: str  # Hash of operation parameters
    result: Any = None
    error: Optional[str] = None
    created_at: datetime = field(default_factory=datetime.utcnow)
    completed_at: Optional[datetime] = None
    expires_at: Optional[datetime] = None
    metadata: dict[str, Any] = field(default_factory=dict)


class IdempotencyStore(ABC):
    """Abstract idempotency store."""
    
    @abstractmethod
    async def get(self, key: str) -> Optional[IdempotencyRecord]:
        pass
    
    @abstractmethod
    async def set(self, record: IdempotencyRecord) -> None:
        pass
    
    @abstractmethod
    async def delete(self, key: str) -> bool:
        pass
    
    @abstractmethod
    async def cleanup_expired(self) -> int:
        pass


class MemoryIdempotencyStore(IdempotencyStore):
    """In-memory idempotency store."""
    
    def __init__(self, default_ttl: int = 86400):  # 24 hours
        self._store: dict[str, IdempotencyRecord] = {}
        self.default_ttl = default_ttl
    
    async def get(self, key: str) -> Optional[IdempotencyRecord]:
        record = self._store.get(key)
        if record and record.expires_at and datetime.utcnow() > record.expires_at:
            # Expired
            del self._store[key]
            return None
        return record
    
    async def set(self, record: IdempotencyRecord) -> None:
        if not record.expires_at:
            record.expires_at = datetime.utcnow() + timedelta(seconds=self.default_ttl)
        self._store[record.key] = record
    
    async def delete(self, key: str) -> bool:
        if key in self._store:
            del self._store[key]
            return True
        return False
    
    async def cleanup_expired(self) -> int:
        now = datetime.utcnow()
        expired = [k for k, v in self._store.items() if v.expires_at and now > v.expires_at]
        for k in expired:
            del self._store[k]
        return len(expired)


class IdempotencyKeyManager:
    """Manages idempotency keys for operations."""
    
    def __init__(
        self,
        store: Optional[IdempotencyStore] = None,
        default_ttl: int = 86400,
    ):
        self.store = store or MemoryIdempotencyStore(default_ttl)
        self.default_ttl = default_ttl
    
    def generate_key(
        self,
        operation: str,
        params: dict[str, Any],
        prefix: str = "idem",
    ) -> str:
        """Generate an idempotency key from operation and parameters."""
        # Create deterministic hash of parameters
        param_str = json.dumps(params, sort_keys=True, default=str)
        hash_obj = hashlib.sha256(param_str.encode())
        param_hash = hash_obj.hexdigest()[:16]
        
        return f"{prefix}:{operation}:{param_hash}"
    
    async def check_and_reserve(
        self,
        key: str,
        operation: str,
        params: dict[str, Any],
        ttl: Optional[int] = None,
    ) -> tuple[bool, Optional[Any]]:
        """
        Check if operation was already executed.
        
        Returns:
            (is_new, existing_result)
            - is_new=True means operation hasn't been executed, safe to proceed
            - is_new=False means operation was already executed, returns cached result
        """
        record = await self.store.get(key)
        
        if record:
            # Operation already executed
            if record.error:
                # Previous execution failed, allow retry
                trace_event("idempotency_retry", key=key, operation=operation)
                return True, None
            
            trace_event("idempotency_hit", key=key, operation=operation)
            return False, record.result
        
        # Reserve the key
        param_str = json.dumps(params, sort_keys=True, default=str)
        operation_hash = hashlib.sha256(param_str.encode()).hexdigest()
        
        record = IdempotencyRecord(
            key=key,
            operation_hash=operation_hash,
        )
        
        if ttl:
            record.expires_at = datetime.utcnow() + timedelta(seconds=ttl)
        else:
            record.expires_at = datetime.utcnow() + timedelta(seconds=self.default_ttl)
        
        await self.store.set(record)
        
        trace_event("idempotency_reserved", key=key, operation=operation)
        return True, None
    
    async def complete(
        self,
        key: str,
        result: Any = None,
        error: Optional[str] = None,
    ) -> None:
        """Mark operation as completed."""
        record = await self.store.get(key)
        
        if record:
            record.completed_at = datetime.utcnow()
            record.result = result
            record.error = error
            await self.store.set(record)
            
            trace_event("idempotency_completed", key=key, has_error=bool(error))
    
    async def get_result(self, key: str) -> Optional[Any]:
        """Get cached result for a key."""
        record = await self.store.get(key)
        if record and record.completed_at and not record.error:
            return record.result
        return None
    
    async def invalidate(self, key: str) -> bool:
        """Invalidate an idempotency key (allow re-execution)."""
        return await self.store.delete(key)
    
    async def cleanup(self) -> int:
        """Clean up expired records."""
        return await self.store.cleanup_expired()
    
    def get_stats(self) -> dict[str, Any]:
        """Get store statistics."""
        if isinstance(self.store, MemoryIdempotencyStore):
            return {
                "total_keys": len(self.store._store),
                "default_ttl": self.default_ttl,
            }
        return {"default_ttl": self.default_ttl}


# Decorator for easy idempotency
def idempotent(
    operation_name: str,
    key_manager: IdempotencyKeyManager,
    key_prefix: str = "idem",
    ttl: Optional[int] = None,
):
    """Decorator to make a function idempotent."""
    def decorator(func):
        async def wrapper(*args, **kwargs):
            # Generate key from function name and arguments
            params = {"args": args, "kwargs": kwargs}
            key = key_manager.generate_key(operation_name, params, key_prefix)
            
            # Check and reserve
            is_new, existing = await key_manager.check_and_reserve(
                key, operation_name, params, ttl
            )
            
            if not is_new:
                return existing
            
            try:
                # Execute function
                if asyncio.iscoroutinefunction(func):
                    result = await func(*args, **kwargs)
                else:
                    result = await asyncio.to_thread(func, *args, **kwargs)
                
                # Mark completed
                await key_manager.complete(key, result=result)
                return result
                
            except Exception as e:
                # Mark failed
                await key_manager.complete(key, error=str(e))
                raise
        
        import asyncio
        return wrapper
    return decorator