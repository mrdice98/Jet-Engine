"""JET ENGINE credentials management.

Secure handling of API keys, tokens, and secrets.
"""

from __future__ import annotations

import os
import base64
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

from ..telemetry import trace_event


@dataclass
class Credential:
    """A single credential."""

    name: str
    value: str
    metadata: dict[str, Any] = field(default_factory=dict)
    encrypted: bool = False


class CredentialStore:
    """Abstract credential store."""

    def get(self, name: str) -> Optional[str]:
        raise NotImplementedError

    def set(self, name: str, value: str) -> None:
        raise NotImplementedError

    def delete(self, name: str) -> bool:
        raise NotImplementedError

    def list(self) -> list[str]:
        raise NotImplementedError


class EnvironmentCredentialStore(CredentialStore):
    """Credentials from environment variables."""

    def __init__(self, prefix: str = "JET_"):
        self.prefix = prefix

    def get(self, name: str) -> Optional[str]:
        return os.environ.get(f"{self.prefix}{name.upper()}")

    def set(self, name: str, value: str) -> None:
        os.environ[f"{self.prefix}{name.upper()}"] = value

    def delete(self, name: str) -> bool:
        key = f"{self.prefix}{name.upper()}"
        if key in os.environ:
            del os.environ[key]
            return True
        return False

    def list(self) -> list[str]:
        return [
            k[len(self.prefix):].lower()
            for k in os.environ
            if k.startswith(self.prefix)
        ]


class FileCredentialStore(CredentialStore):
    """Credentials from a file (e.g., .env)."""

    def __init__(self, path: str):
        self.path = Path(path)
        self._cache: dict[str, str] = {}
        self._loaded = False

    def _load(self) -> None:
        if self._loaded:
            return
        if self.path.exists():
            with open(self.path, "r") as f:
                for line in f:
                    line = line.strip()
                    if line and not line.startswith("#") and "=" in line:
                        key, value = line.split("=", 1)
                        self._cache[key.strip()] = value.strip()
        self._loaded = True

    def get(self, name: str) -> Optional[str]:
        self._load()
        return self._cache.get(name)

    def set(self, name: str, value: str) -> None:
        self._load()
        self._cache[name] = value
        self._save()

    def delete(self, name: str) -> bool:
        self._load()
        if name in self._cache:
            del self._cache[name]
            self._save()
            return True
        return False

    def list(self) -> list[str]:
        self._load()
        return list(self._cache.keys())

    def _save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with open(self.path, "w") as f:
            for key, value in self._cache.items():
                f.write(f"{key}={value}\n")


class KeyringCredentialStore(CredentialStore):
    """Credentials from system keyring."""

    def __init__(self, service_name: str = "jet-engine"):
        self.service_name = service_name
        self._keyring = None
        try:
            import keyring
            self._keyring = keyring
        except ImportError:
            pass

    def get(self, name: str) -> Optional[str]:
        if not self._keyring:
            return None
        return self._keyring.get_password(self.service_name, name)

    def set(self, name: str, value: str) -> None:
        if not self._keyring:
            raise RuntimeError("keyring not available")
        self._keyring.set_password(self.service_name, name, value)

    def delete(self, name: str) -> bool:
        if not self._keyring:
            return False
        try:
            self._keyring.delete_password(self.service_name, name)
            return True
        except Exception:
            return False

    def list(self) -> list[str]:
        # Keyring doesn't support listing
        return []


class CredentialManager:
    """Manages credentials from multiple sources."""

    def __init__(self):
        self._stores: list[CredentialStore] = [
            EnvironmentCredentialStore(),
        ]
        self._cache: dict[str, str] = {}

    def add_store(self, store: CredentialStore, priority: int = 0) -> None:
        """Add a credential store with priority (higher = checked first)."""
        self._stores.insert(0 if priority > 0 else len(self._stores), store)

    def get(self, name: str, default: Optional[str] = None) -> Optional[str]:
        """Get a credential, checking all stores in priority order."""
        # Check cache first
        if name in self._cache:
            return self._cache[name]

        # Check stores
        for store in self._stores:
            value = store.get(name)
            if value is not None:
                self._cache[name] = value
                trace_event("credential.loaded", name=name)
                return value

        return default

    def set(self, name: str, value: str, store_index: int = 0) -> None:
        """Set a credential in a specific store."""
        if 0 <= store_index < len(self._stores):
            self._stores[store_index].set(name, value)
            self._cache[name] = value
        else:
            raise IndexError("Invalid store index")

    def require(self, name: str) -> str:
        """Get a credential, raising if not found."""
        value = self.get(name)
        if value is None:
            raise ValueError(f"Required credential '{name}' not found")
        return value

    def list_all(self) -> dict[str, str]:
        """List all credentials from all stores."""
        result = {}
        for store in self._stores:
            for name in store.list():
                if name not in result:
                    result[name] = store.get(name) or ""
        return result

    def clear_cache(self) -> None:
        """Clear credential cache."""
        self._cache.clear()


# Global credential manager
_credential_manager: Optional[CredentialManager] = None


def get_credential_manager() -> CredentialManager:
    """Get the global credential manager."""
    global _credential_manager
    if _credential_manager is None:
        _credential_manager = CredentialManager()
        # Try to load .env file
        env_path = Path.cwd() / ".env"
        if env_path.exists():
            _credential_manager.add_store(FileCredentialStore(str(env_path)), priority=1)
        # Try to add keyring
        try:
            _credential_manager.add_store(KeyringCredentialStore(), priority=2)
        except Exception:
            pass
    return _credential_manager


def get_credential(name: str, default: Optional[str] = None) -> Optional[str]:
    """Convenience function to get a credential."""
    return get_credential_manager().get(name, default)


def require_credential(name: str) -> str:
    """Convenience function to require a credential."""
    return get_credential_manager().require(name)


__all__ = [
    "Credential",
    "CredentialStore",
    "EnvironmentCredentialStore",
    "FileCredentialStore",
    "KeyringCredentialStore",
    "CredentialManager",
    "get_credential_manager",
    "get_credential",
    "require_credential",
]