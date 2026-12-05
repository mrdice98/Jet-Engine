"""JET ENGINE configuration system.

Provides schema-driven configuration with support for:
- YAML and TOML configuration files
- Environment variable overrides
- Agent-specific configurations
- Schema validation
- Provider, tool, memory, logging, and security configuration
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field, fields
from pathlib import Path
from typing import Any, Optional
import yaml

try:
    import tomllib
except ImportError:
    import tomli as tomllib

from .exceptions import ConfigurationError


@dataclass
class ProviderConfig:
    """Configuration for a single LLM provider."""

    name: str
    api_key: Optional[str] = None
    base_url: Optional[str] = None
    organization: Optional[str] = None
    default_model: Optional[str] = None
    models: list[str] = field(default_factory=list)
    timeout: float = 60.0
    max_retries: int = 3
    extra_headers: dict[str, str] = field(default_factory=dict)
    extra_params: dict[str, Any] = field(default_factory=dict)
    enabled: bool = True

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ProviderConfig:
        name = data.get("name", "")
        api_key = data.get("api_key")
        if not api_key:
            api_key_env = data.get("api_key_env")
            if api_key_env:
                api_key = os.environ.get(api_key_env)
            else:
                api_key = os.environ.get(f"JET_{name.upper()}_API_KEY")
        
        return cls(
            name=name,
            api_key=api_key,
            base_url=data.get("base_url"),
            organization=data.get("organization"),
            default_model=data.get("default_model"),
            models=data.get("models", []),
            timeout=data.get("timeout", 60.0),
            max_retries=data.get("max_retries", 3),
            extra_headers=data.get("extra_headers", {}),
            extra_params=data.get("extra_params", {}),
            enabled=data.get("enabled", True),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "api_key": self.api_key,
            "base_url": self.base_url,
            "organization": self.organization,
            "default_model": self.default_model,
            "models": self.models,
            "timeout": self.timeout,
            "max_retries": self.max_retries,
            "extra_headers": self.extra_headers,
            "extra_params": self.extra_params,
            "enabled": self.enabled,
        }


@dataclass
class ToolConfig:
    """Configuration for tool permissions and settings."""

    enabled_tools: list[str] = field(default_factory=list)
    disabled_tools: list[str] = field(default_factory=list)
    tool_timeouts: dict[str, float] = field(default_factory=dict)
    tool_permissions: dict[str, dict[str, Any]] = field(default_factory=dict)
    approval_required: list[str] = field(default_factory=list)
    sandbox_enabled: bool = True
    max_concurrent_tools: int = 5

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ToolConfig:
        return cls(
            enabled_tools=data.get("enabled_tools", []),
            disabled_tools=data.get("disabled_tools", []),
            tool_timeouts=data.get("tool_timeouts", {}),
            tool_permissions=data.get("tool_permissions", {}),
            approval_required=data.get("approval_required", []),
            sandbox_enabled=data.get("sandbox_enabled", True),
            max_concurrent_tools=data.get("max_concurrent_tools", 5),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "enabled_tools": self.enabled_tools,
            "disabled_tools": self.disabled_tools,
            "tool_timeouts": self.tool_timeouts,
            "tool_permissions": self.tool_permissions,
            "approval_required": self.approval_required,
            "sandbox_enabled": self.sandbox_enabled,
            "max_concurrent_tools": self.max_concurrent_tools,
        }


@dataclass
class MemoryConfig:
    """Configuration for memory system."""

    provider: str = "sqlite"
    namespace: str = "default"
    connection_string: Optional[str] = None
    max_context_tokens: int = 8000
    auto_summarize: bool = True
    summarization_model: Optional[str] = None
    retention_days: int = 90
    embedding_model: Optional[str] = None
    extra_config: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> MemoryConfig:
        return cls(
            provider=data.get("provider", "sqlite"),
            namespace=data.get("namespace", "default"),
            connection_string=data.get("connection_string"),
            max_context_tokens=data.get("max_context_tokens", 8000),
            auto_summarize=data.get("auto_summarize", True),
            summarization_model=data.get("summarization_model"),
            retention_days=data.get("retention_days", 90),
            embedding_model=data.get("embedding_model"),
            extra_config=data.get("extra_config", {}),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "provider": self.provider,
            "namespace": self.namespace,
            "connection_string": self.connection_string,
            "max_context_tokens": self.max_context_tokens,
            "auto_summarize": self.auto_summarize,
            "summarization_model": self.summarization_model,
            "retention_days": self.retention_days,
            "embedding_model": self.embedding_model,
            "extra_config": self.extra_config,
        }


@dataclass
class LoggingConfig:
    """Configuration for logging and telemetry."""

    level: str = "INFO"
    format: str = "json"
    output: str = "stdout"
    file_path: Optional[str] = None
    max_file_size_mb: int = 100
    backup_count: int = 5
    redact_secrets: bool = True
    telemetry_enabled: bool = False
    telemetry_endpoint: Optional[str] = None

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> LoggingConfig:
        return cls(
            level=data.get("level", "INFO"),
            format=data.get("format", "json"),
            output=data.get("output", "stdout"),
            file_path=data.get("file_path"),
            max_file_size_mb=data.get("max_file_size_mb", 100),
            backup_count=data.get("backup_count", 5),
            redact_secrets=data.get("redact_secrets", True),
            telemetry_enabled=data.get("telemetry_enabled", False),
            telemetry_endpoint=data.get("telemetry_endpoint"),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "level": self.level,
            "format": self.format,
            "output": self.output,
            "file_path": self.file_path,
            "max_file_size_mb": self.max_file_size_mb,
            "backup_count": self.backup_count,
            "redact_secrets": self.redact_secrets,
            "telemetry_enabled": self.telemetry_enabled,
            "telemetry_endpoint": self.telemetry_endpoint,
        }


@dataclass
class SecurityConfig:
    """Configuration for security policies."""

    allow_file_read: list[str] = field(default_factory=lambda: ["./"])
    allow_file_write: list[str] = field(default_factory=lambda: ["./"])
    allow_network: list[str] = field(default_factory=list)
    allow_commands: list[str] = field(default_factory=list)
    deny_commands: list[str] = field(default_factory=list)
    max_execution_time: int = 300
    max_memory_mb: int = 512
    sandbox_profile: str = "default"
    require_approval_for: list[str] = field(default_factory=list)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> SecurityConfig:
        return cls(
            allow_file_read=data.get("allow_file_read", ["./"]),
            allow_file_write=data.get("allow_file_write", ["./"]),
            allow_network=data.get("allow_network", []),
            allow_commands=data.get("allow_commands", []),
            deny_commands=data.get("deny_commands", []),
            max_execution_time=data.get("max_execution_time", 300),
            max_memory_mb=data.get("max_memory_mb", 512),
            sandbox_profile=data.get("sandbox_profile", "default"),
            require_approval_for=data.get("require_approval_for", []),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "allow_file_read": self.allow_file_read,
            "allow_file_write": self.allow_file_write,
            "allow_network": self.allow_network,
            "allow_commands": self.allow_commands,
            "deny_commands": self.deny_commands,
            "max_execution_time": self.max_execution_time,
            "max_memory_mb": self.max_memory_mb,
            "sandbox_profile": self.sandbox_profile,
            "require_approval_for": self.require_approval_for,
        }


@dataclass
class SessionConfig:
    """Configuration for session persistence."""

    storage_backend: str = "sqlite"
    connection_string: Optional[str] = None
    auto_save: bool = True
    save_interval_seconds: int = 30
    max_history_tokens: int = 100000
    compression_enabled: bool = True

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> SessionConfig:
        return cls(
            storage_backend=data.get("storage_backend", "sqlite"),
            connection_string=data.get("connection_string"),
            auto_save=data.get("auto_save", True),
            save_interval_seconds=data.get("save_interval_seconds", 30),
            max_history_tokens=data.get("max_history_tokens", 100000),
            compression_enabled=data.get("compression_enabled", True),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "storage_backend": self.storage_backend,
            "connection_string": self.connection_string,
            "auto_save": self.auto_save,
            "save_interval_seconds": self.save_interval_seconds,
            "max_history_tokens": self.max_history_tokens,
            "compression_enabled": self.compression_enabled,
        }


@dataclass
class AgentConfig:
    """Complete configuration for a JET ENGINE agent."""

    agent_id: str
    name: str
    description: str = ""
    system_instructions: str = ""
    default_provider: str = "openai"
    default_model: Optional[str] = None
    providers: dict[str, ProviderConfig] = field(default_factory=dict)
    tools: ToolConfig = field(default_factory=ToolConfig)
    memory: MemoryConfig = field(default_factory=MemoryConfig)
    logging: LoggingConfig = field(default_factory=LoggingConfig)
    security: SecurityConfig = field(default_factory=SecurityConfig)
    session: SessionConfig = field(default_factory=SessionConfig)
    metadata: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> AgentConfig:
        providers = {}
        for name, pdata in data.get("providers", {}).items():
            if isinstance(pdata, dict):
                pdata["name"] = name
                providers[name] = ProviderConfig.from_dict(pdata)

        return cls(
            agent_id=data.get("agent_id", ""),
            name=data.get("name", ""),
            description=data.get("description", ""),
            system_instructions=data.get("system_instructions", ""),
            default_provider=data.get("default_provider", "openai"),
            default_model=data.get("default_model"),
            providers=providers,
            tools=ToolConfig.from_dict(data.get("tools", {})),
            memory=MemoryConfig.from_dict(data.get("memory", {})),
            logging=LoggingConfig.from_dict(data.get("logging", {})),
            security=SecurityConfig.from_dict(data.get("security", {})),
            session=SessionConfig.from_dict(data.get("session", {})),
            metadata=data.get("metadata", {}),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "agent_id": self.agent_id,
            "name": self.name,
            "description": self.description,
            "system_instructions": self.system_instructions,
            "default_provider": self.default_provider,
            "default_model": self.default_model,
            "providers": {name: p.to_dict() for name, p in self.providers.items()},
            "tools": self.tools.to_dict(),
            "memory": self.memory.to_dict(),
            "logging": self.logging.to_dict(),
            "security": self.security.to_dict(),
            "session": self.session.to_dict(),
            "metadata": self.metadata,
        }

    def get_provider(self, name: Optional[str] = None) -> ProviderConfig:
        """Get provider configuration by name."""
        provider_name = name or self.default_provider
        if provider_name not in self.providers:
            raise ConfigurationError(
                f"Provider '{provider_name}' not configured",
                field="providers",
            )
        return self.providers[provider_name]

    def validate(self) -> list[str]:
        """Validate configuration and return list of errors."""
        errors = []

        if not self.agent_id:
            errors.append("agent_id is required")
        if not self.name:
            errors.append("name is required")
        if not self.system_instructions:
            errors.append("system_instructions is required")
        if not self.providers:
            errors.append("At least one provider must be configured")
        elif self.default_provider not in self.providers:
            errors.append(f"Default provider '{self.default_provider}' not in providers")

        for name, provider in self.providers.items():
            if provider.enabled and not provider.default_model and not provider.models:
                errors.append(f"Provider '{name}' has no default_model or models listed")

        return errors

    def save(self, path: str | Path) -> None:
        """Save configuration to YAML file."""
        import yaml
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            yaml.safe_dump(self.to_dict(), f, default_flow_style=False, sort_keys=False)


def load_config(path: str | Path) -> AgentConfig:
    """Load agent configuration from YAML or TOML file.

    Supports environment variable substitution using ${VAR} or ${VAR:-default} syntax.
    """
    path = Path(path)
    if not path.exists():
        raise ConfigurationError(f"Configuration file not found: {path}", config_path=str(path))

    content = path.read_text(encoding="utf-8")

    # Substitute environment variables
    content = _substitute_env_vars(content)

    if path.suffix.lower() in (".yaml", ".yml"):
        data = yaml.safe_load(content)
    elif path.suffix.lower() == ".toml":
        data = tomllib.loads(content)
    else:
        raise ConfigurationError(
            f"Unsupported configuration format: {path.suffix}",
            config_path=str(path),
        )

    if not isinstance(data, dict):
        raise ConfigurationError(
            "Configuration root must be a mapping",
            config_path=str(path),
        )

    config = AgentConfig.from_dict(data)

    # Validate
    errors = config.validate()
    if errors:
        raise ConfigurationError(
            f"Configuration validation failed: {'; '.join(errors)}",
            config_path=str(path),
        )

    return config


def _substitute_env_vars(content: str) -> str:
    """Substitute ${VAR} and ${VAR:-default} with environment variables."""
    import re

    def replace_var(match: re.Match) -> str:
        var_expr = match.group(1)
        if ":-" in var_expr:
            var_name, default = var_expr.split(":-", 1)
            return os.environ.get(var_name, default)
        return os.environ.get(var_expr, match.group(0))

    return re.sub(r"\$\{([^}]+)\}", replace_var, content)


@dataclass
class ContextConfig:
    """Configuration for context management."""

    max_tokens: int = 8000
    reserved_tokens: int = 500
    compression_strategy: str = "auto"
    summarization_model: Optional[str] = None

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ContextConfig:
        return cls(
            max_tokens=data.get("max_tokens", 8000),
            reserved_tokens=data.get("reserved_tokens", 500),
            compression_strategy=data.get("compression_strategy", "auto"),
            summarization_model=data.get("summarization_model"),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "max_tokens": self.max_tokens,
            "reserved_tokens": self.reserved_tokens,
            "compression_strategy": self.compression_strategy,
            "summarization_model": self.summarization_model,
        }


@dataclass
class OrchestratorConfig:
    """Configuration for the orchestrator."""

    max_turns: int = 10
    max_tokens: Optional[int] = None
    temperature: float = 0.7
    enable_tool_calling: bool = True
    tool_timeout: float = 30.0
    parallel_tools: bool = True
    session: SessionConfig = field(default_factory=SessionConfig)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> OrchestratorConfig:
        return cls(
            max_turns=data.get("max_turns", 10),
            max_tokens=data.get("max_tokens"),
            temperature=data.get("temperature", 0.7),
            enable_tool_calling=data.get("enable_tool_calling", True),
            tool_timeout=data.get("tool_timeout", 30.0),
            parallel_tools=data.get("parallel_tools", True),
            session=SessionConfig.from_dict(data.get("session", {})),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "max_turns": self.max_turns,
            "max_tokens": self.max_tokens,
            "temperature": self.temperature,
            "enable_tool_calling": self.enable_tool_calling,
            "tool_timeout": self.tool_timeout,
            "parallel_tools": self.parallel_tools,
            "session": self.session.to_dict(),
        }


def create_agent_config(
    agent_id: str,
    name: str,
    system_instructions: str,
    default_provider: str = "openai",
    default_model: Optional[str] = None,
    **kwargs,
) -> AgentConfig:
    """Create a basic agent configuration programmatically."""
    providers = {default_provider: ProviderConfig(
        name=default_provider,
        default_model=default_model,
    )}
    return AgentConfig(
        agent_id=agent_id,
        name=name,
        system_instructions=system_instructions,
        default_provider=default_provider,
        default_model=default_model,
        providers=providers,
        **kwargs,
    )