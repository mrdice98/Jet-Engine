"""JET ENGINE - AI Agent Engine for LUMA, INKLING, LEXI, MIDZERO."""

from __future__ import annotations

__version__ = "0.2.0"
__author__ = "JET ENGINE Team"
__license__ = "MIT"

# Core exports
from .agent import Agent, AgentResponse, AgentSession, create_agent

# API exports
from .api import create_app, run_server

# Browser exports
from .browser import (
    Browser,
    BrowserConfig,
    BrowserSession,
    BrowserTool,
)
from .config import (
    AgentConfig,
    ContextConfig,
    LoggingConfig,
    MemoryConfig,
    OrchestratorConfig,
    ProviderConfig,
    SecurityConfig,
    SessionConfig,
    ToolConfig,
    create_agent_config,
    load_config,
)

# Core runtime exports
from .core import (
    ContextCompressor,
    ContextManager,
    ContextWindow,
    ConversationLoop,
    FileSessionStore,
    InMemorySessionStore,
    LoopConfig,
    LoopResult,
    Orchestrator,
    OrchestratorStats,
    SessionManager,
    SessionMetadata,
    SessionState,
    SessionStore,
    Turn,
    TurnContext,
    TurnManager,
    TurnPhase,
    TurnResult,
    create_conversation_loop,
    create_orchestrator,
)

# Credentials exports
from .credentials import (
    Credential,
    CredentialManager,
    CredentialStore,
    EnvironmentCredentialStore,
    FileCredentialStore,
    KeyringCredentialStore,
    get_credential,
    get_credential_manager,
    require_credential,
)

# Delegation exports
from .delegation import (
    DelegationManager,
    DelegationStatus,
    DelegationTask,
    Workflow,
    WorkflowExecutor,
    WorkflowStep,
)
from .exceptions import (
    AgentInitializationError,
    AgentRuntimeError,
    ConfigurationError,
    JETEngineError,
    ProviderError,
    SecurityError,
    ToolExecutionError,
    ValidationError,
)

# Memory exports
from .memory import (
    InMemoryMemoryStore,
    MemoryEntry,
    MemoryManager,
    MemoryStore,
    MemoryType,
)

# Persistence exports
from .persistence import (
    FileBackend,
    MemoryBackend,
    PersistenceBackend,
    PersistenceConfig,
    PersistenceManager,
    SQLiteBackend,
)

# Protocols exports
from .protocols import (
    AgentProtocol,
    MessageType,
    ProtocolHandler,
    ProtocolMessage,
    ProtocolVersion,
)

# Provider exports
from .providers import (
    BaseProvider,
    ChatCompletionChunk,
    ChatCompletionRequest,
    ChatCompletionResponse,
    ChatMessage,
    ModelInfo,
    ProviderCapability,
    ProviderRegistry,
    ToolDefinition,
    create_provider_from_config,
    get_provider_registry,
    register_provider,
)

# Scheduler exports
from .scheduler import (
    ScheduledTask,
    Scheduler,
    TaskStatus,
    get_scheduler,
    schedule_task,
)

# Security exports
from .security import (
    ContentFilter,
    InputValidator,
    RateLimiter,
    SecurityPolicy,
    ValidationRule,
    check_rate_limit,
    detect_sensitive_content,
    filter_content,
    sanitize_input,
    validate_input,
)

# Skills exports
from .skills import (
    SkillDefinition,
    SkillExecutor,
    SkillParameter,
    SkillRegistry,
    get_skill_registry,
    register_skill,
)

# Telemetry exports
from .telemetry import (
    get_logger,
    get_trace_context,
    register_health_check,
    run_health_checks,
    set_trace_context,
    setup_logging,
    trace_event,
    trace_span,
)

# Tools exports
from .tools import (
    PolicyAction,
    ToolDefinition,
    ToolDispatcher,
    ToolExecutor,
    ToolGuardrails,
    ToolParameter,
    ToolPolicy,
    ToolRegistry,
    ToolResult,
    create_default_guardrails,
    dispatch_tool,
    execute_tool,
    get_tool_registry,
    register_tool,
)

__all__ = [
    # Version
    "__version__",
    "__author__",
    "__license__",

    # Core
    "Agent",
    "AgentResponse",
    "AgentSession",
    "create_agent",

    # Config
    "AgentConfig",
    "ProviderConfig",
    "ToolConfig",
    "MemoryConfig",
    "LoggingConfig",
    "SecurityConfig",
    "SessionConfig",
    "ContextConfig",
    "OrchestratorConfig",
    "load_config",
    "create_agent_config",

    # Exceptions
    "JetEngineError",
    "ConfigurationError",
    "ProviderError",
    "AgentInitializationError",
    "AgentRuntimeError",
    "ToolExecutionError",
    "ValidationError",
    "SecurityError",

    # Providers
    "BaseProvider",
    "ChatCompletionRequest",
    "ChatCompletionResponse",
    "ChatCompletionChunk",
    "ChatMessage",
    "ModelInfo",
    "ProviderCapability",
    "ToolDefinition",
    "ProviderRegistry",
    "get_provider_registry",
    "register_provider",
    "create_provider_from_config",

    # Core runtime
    "ConversationLoop",
    "LoopConfig",
    "LoopResult",
    "TurnResult",
    "TurnPhase",
    "Turn",
    "TurnContext",
    "TurnManager",
    "ContextWindow",
    "ContextManager",
    "ContextCompressor",
    "SessionState",
    "SessionMetadata",
    "SessionManager",
    "SessionStore",
    "InMemoryMemoryStore",
    "FileSessionStore",
    "Orchestrator",
    "OrchestratorStats",
    "create_orchestrator",
    "create_conversation_loop",

    # Tools
    "ToolRegistry",
    "ToolDefinition",
    "ToolParameter",
    "get_tool_registry",
    "register_tool",
    "ToolExecutor",
    "ToolResult",
    "execute_tool",
    "ToolDispatcher",
    "dispatch_tool",
    "ToolGuardrails",
    "ToolPolicy",
    "PolicyAction",
    "create_default_guardrails",

    # Memory
    "MemoryType",
    "MemoryEntry",
    "MemoryStore",
    "InMemoryMemoryStore",
    "MemoryManager",

    # Skills
    "SkillParameter",
    "SkillDefinition",
    "SkillRegistry",
    "SkillExecutor",
    "get_skill_registry",
    "register_skill",

    # Delegation
    "DelegationStatus",
    "DelegationTask",
    "DelegationManager",
    "Workflow",
    "WorkflowStep",
    "WorkflowExecutor",

    # Persistence
    "PersistenceConfig",
    "PersistenceBackend",
    "SQLiteBackend",
    "FileBackend",
    "MemoryBackend",
    "PersistenceManager",

    # Credentials
    "Credential",
    "CredentialStore",
    "EnvironmentCredentialStore",
    "FileCredentialStore",
    "KeyringCredentialStore",
    "CredentialManager",
    "get_credential_manager",
    "get_credential",
    "require_credential",

    # Security
    "SecurityPolicy",
    "ValidationRule",
    "InputValidator",
    "ContentFilter",
    "RateLimiter",
    "validate_input",
    "sanitize_input",
    "filter_content",
    "detect_sensitive_content",
    "check_rate_limit",

    # Scheduler
    "TaskStatus",
    "ScheduledTask",
    "Scheduler",
    "get_scheduler",
    "schedule_task",

    # Protocols
    "MessageType",
    "ProtocolVersion",
    "ProtocolMessage",
    "ProtocolHandler",
    "AgentProtocol",

    # Browser
    "BrowserConfig",
    "BrowserSession",
    "Browser",
    "BrowserTool",

    # Telemetry
    "setup_logging",
    "get_logger",
    "set_trace_context",
    "get_trace_context",
    "trace_event",
    "trace_span",
    "register_health_check",
    "run_health_checks",

    # API
    "create_app",
    "run_server",
]
