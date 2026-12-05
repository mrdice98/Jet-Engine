"""Cancellation Token - Cooperative cancellation for long-running operations."""

from __future__ import annotations

import threading
from dataclasses import dataclass, field
from typing import Callable, Optional


class CancellationError(Exception):
    """Raised when an operation is cancelled."""
    
    def __init__(self, reason: str = "Operation cancelled"):
        self.reason = reason
        super().__init__(reason)


@dataclass
class CancellationToken:
    """Token for cooperative cancellation.
    
    Usage:
        token = CancellationToken()
        
        # In long-running operation:
        for item in items:
            token.check()  # Raises CancellationError if cancelled
            process(item)
        
        # To cancel:
        token.cancel()
    """
    
    _cancelled: bool = False
    _reason: Optional[str] = None
    _callbacks: list[Callable[[], None]] = field(default_factory=list)
    _lock: threading.Lock = field(default_factory=threading.Lock)
    
    def cancel(self, reason: str = "Cancelled by user") -> None:
        """Request cancellation."""
        with self._lock:
            if not self._cancelled:
                self._cancelled = True
                self._reason = reason
                # Fire callbacks
                for callback in self._callbacks:
                    try:
                        callback()
                    except Exception:
                        pass
    
    def check(self) -> None:
        """Check if cancelled, raise if so."""
        if self._cancelled:
            raise CancellationError(self._reason or "Operation cancelled")
    
    @property
    def is_cancelled(self) -> bool:
        """Check if cancelled without raising."""
        return self._cancelled
    
    @property
    def reason(self) -> Optional[str]:
        """Get cancellation reason."""
        return self._reason
    
    def on_cancel(self, callback: Callable[[], None]) -> None:
        """Register a callback to be called on cancellation."""
        with self._lock:
            if self._cancelled:
                # Already cancelled, call immediately
                try:
                    callback()
                except Exception:
                    pass
            else:
                self._callbacks.append(callback)
    
    def remove_callback(self, callback: Callable[[], None]) -> bool:
        """Remove a previously registered callback."""
        with self._lock:
            try:
                self._callbacks.remove(callback)
                return True
            except ValueError:
                return False
    
    def __enter__(self) -> CancellationToken:
        return self
    
    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        # Clean up callbacks on exit
        self._callbacks.clear()
    
    def create_child(self) -> CancellationToken:
        """Create a child token that cancels when parent cancels."""
        child = CancellationToken()
        
        def on_parent_cancel():
            child.cancel(f"Parent cancelled: {self._reason}")
        
        self.on_cancel(on_parent_cancel)
        return child


class CancellationTokenSource:
    """Factory for linked cancellation tokens."""
    
    def __init__(self):
        self._token = CancellationToken()
    
    @property
    def token(self) -> CancellationToken:
        return self._token
    
    def cancel(self, reason: str = "Cancelled by source") -> None:
        self._token.cancel(reason)
    
    def create_linked_token(self) -> CancellationToken:
        """Create a token linked to this source."""
        return self._token.create_child()


def create_cancellation_token() -> tuple[CancellationToken, Callable[[], None]]:
    """Create a token and a cancel function.
    
    Returns:
        (token, cancel_function)
    """
    token = CancellationToken()
    return token, token.cancel