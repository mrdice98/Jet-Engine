"""JET ENGINE exception hierarchy."""

from typing import Any


class JETEngineError(Exception):
    """Base exception for all JET ENGINE errors."""

    def __init__(self, message: str, *, details: dict[str, Any] | None = None):
        super().__init__(message)
        self.message = message
        self.details = details or {}

    def __str__(self) -> str:
        if self.details:
            return f"{self.message} (details: {self.details})"
        return self.message


class ConfigurationError(JETEngineError):
    """Raised when configuration is invalid or missing."""

    def __init__(
        self,
        message: str,
        *,
        config_path: str | None = None,
        field: str | None = None,
        details: dict[str, Any] | None = None,
    ):
        super().__init__(message, details=details)
        self.config_path = config_path
        self.field = field


class ProviderError(JETEngineError):
    """Raised when a provider operation fails."""

    def __init__(
        self,
        message: str,
        *,
        provider: str | None = None,
        model: str | None = None,
        status_code: int | None = None,
        details: dict[str, Any] | None = None,
    ):
        super().__init__(message, details=details)
        self.provider = provider
        self.model = model
        self.status_code = status_code


class ProviderAuthenticationError(ProviderError):
    """Raised when provider authentication fails."""

    pass


class ProviderRateLimitError(ProviderError):
    """Raised when provider rate limit is exceeded."""

    def __init__(
        self,
        message: str,
        *,
        provider: str | None = None,
        model: str | None = None,
        retry_after: float | None = None,
        details: dict[str, Any] | None = None,
    ):
        super().__init__(message, provider=provider, model=model, details=details)
        self.retry_after = retry_after


class ProviderTimeoutError(ProviderError):
    """Raised when provider request times out."""

    pass


class ProviderNotFoundError(ProviderError):
    """Raised when a provider is not found or not configured."""

    pass


class ModelNotFoundError(ProviderError):
    """Raised when a model is not found or not available."""

    pass


class ToolError(JETEngineError):
    """Raised when a tool operation fails."""

    def __init__(
        self,
        message: str,
        *,
        tool_name: str | None = None,
        tool_args: dict[str, Any] | None = None,
        details: dict[str, Any] | None = None,
    ):
        super().__init__(message, details=details)
        self.tool_name = tool_name
        self.tool_args = tool_args


class ToolNotFoundError(ToolError):
    """Raised when a tool is not found."""

    pass


class ToolExecutionError(ToolError):
    """Raised when tool execution fails."""

    def __init__(
        self,
        message: str,
        *,
        tool_name: str | None = None,
        tool_args: dict[str, Any] | None = None,
        exit_code: int | None = None,
        stdout: str | None = None,
        stderr: str | None = None,
        details: dict[str, Any] | None = None,
    ):
        super().__init__(message, tool_name=tool_name, tool_args=tool_args, details=details)
        self.exit_code = exit_code
        self.stdout = stdout
        self.stderr = stderr


class ToolTimeoutError(ToolError):
    """Raised when tool execution times out."""

    pass


class ToolPermissionError(ToolError):
    """Raised when tool execution is denied by permission policy."""

    pass


class MemoryError(JETEngineError):
    """Raised when a memory operation fails."""

    def __init__(
        self,
        message: str,
        *,
        memory_provider: str | None = None,
        details: dict[str, Any] | None = None,
    ):
        super().__init__(message, details=details)
        self.memory_provider = memory_provider


class MemoryProviderNotFoundError(MemoryError):
    """Raised when a memory provider is not found."""

    pass


class SessionError(JETEngineError):
    """Raised when a session operation fails."""

    def __init__(
        self,
        message: str,
        *,
        session_id: str | None = None,
        details: dict[str, Any] | None = None,
    ):
        super().__init__(message, details=details)
        self.session_id = session_id


class SessionNotFoundError(SessionError):
    """Raised when a session is not found."""

    pass


class SecurityError(JETEngineError):
    """Raised when a security policy is violated."""

    def __init__(
        self,
        message: str,
        *,
        policy: str | None = None,
        resource: str | None = None,
        details: dict[str, Any] | None = None,
    ):
        super().__init__(message, details=details)
        self.policy = policy
        self.resource = resource


class ValidationError(JETEngineError):
    """Raised when validation fails."""

    def __init__(
        self,
        message: str,
        *,
        field: str | None = None,
        value: Any = None,
        details: dict[str, Any] | None = None,
    ):
        super().__init__(message, details=details)
        self.field = field
        self.value = value


class AgentInitializationError(JETEngineError):
    """Raised when agent initialization fails."""

    pass


class AgentRuntimeError(JETEngineError):
    """Raised when agent runtime encounters an error."""

    def __init__(
        self,
        message: str,
        *,
        turn: int | None = None,
        details: dict[str, Any] | None = None,
    ):
        super().__init__(message, details=details)
        self.turn = turn
