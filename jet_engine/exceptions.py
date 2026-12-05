"""JET ENGINE exception hierarchy."""

from typing import Any, Optional


class JETEngineError(Exception):
    """Base exception for all JET ENGINE errors."""

    def __init__(self, message: str, *, details: Optional[dict[str, Any]] = None):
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
        config_path: Optional[str] = None,
        field: Optional[str] = None,
        details: Optional[dict[str, Any]] = None,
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
        provider: Optional[str] = None,
        model: Optional[str] = None,
        status_code: Optional[int] = None,
        details: Optional[dict[str, Any]] = None,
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
        provider: Optional[str] = None,
        model: Optional[str] = None,
        retry_after: Optional[float] = None,
        details: Optional[dict[str, Any]] = None,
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
        tool_name: Optional[str] = None,
        tool_args: Optional[dict[str, Any]] = None,
        details: Optional[dict[str, Any]] = None,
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
        tool_name: Optional[str] = None,
        tool_args: Optional[dict[str, Any]] = None,
        exit_code: Optional[int] = None,
        stdout: Optional[str] = None,
        stderr: Optional[str] = None,
        details: Optional[dict[str, Any]] = None,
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
        memory_provider: Optional[str] = None,
        details: Optional[dict[str, Any]] = None,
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
        session_id: Optional[str] = None,
        details: Optional[dict[str, Any]] = None,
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
        policy: Optional[str] = None,
        resource: Optional[str] = None,
        details: Optional[dict[str, Any]] = None,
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
        field: Optional[str] = None,
        value: Any = None,
        details: Optional[dict[str, Any]] = None,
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
        turn: Optional[int] = None,
        details: Optional[dict[str, Any]] = None,
    ):
        super().__init__(message, details=details)
        self.turn = turn