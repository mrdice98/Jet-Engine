"""JET ENGINE - AI Agent Engine for LUMA, INKLING, LEXI, MIDZERO."""

from __future__ import annotations

__version__ = "0.2.0"
__author__ = "JET ENGINE Team"
__license__ = "MIT"

# Core exports
from .agent import Agent, AgentResponse, AgentSession, create_agent
from .config import (
    AgentConfig,
    ProviderConfig,
    ToolConfig,
    MemoryConfig,
    LoggingConfig,
    SecurityConfig,
    SessionConfig,
    ContextConfig,
    OrchestratorConfig,
    load_config,
    create_agent_config,
)
from .exceptions import (
    JETEngineError,
    ConfigurationError,
    ProviderError,
    AgentInitializationError,
    AgentRuntimeError,
    ToolExecutionError,
    ValidationError,
    SecurityError,
)

# Provider exports
from .providers import (
    BaseProvider,
    ChatCompletionRequest,
    ChatCompletionResponse,
    ChatCompletionChunk,
    ChatMessage,
    ModelInfo,
    ProviderCapability,
    ToolDefinition,
    ProviderRegistry,
    get_provider_registry,
    register_provider,
    create_provider_from_config,
)

# Core runtime exports
from .core import (
    ConversationLoop,
    LoopConfig,
    LoopResult,
    TurnResult,
    TurnPhase,
    Turn,
    TurnContext,
    TurnManager,
    ContextWindow,
    ContextManager,
    ContextCompressor,
    SessionState,
    SessionMetadata,
    SessionManager,
    SessionStore,
    InMemorySessionStore,
    FileSessionStore,
    Orchestrator,
    OrchestratorStats,
    create_orchestrator,
    create_conversation_loop,
)

# Tools exports
from .tools import (
    ToolRegistry,
    ToolDefinition,
    ToolParameter,
    get_tool_registry,
    register_tool,
    ToolExecutor,
    ToolResult,
    execute_tool,
    ToolDispatcher,
    dispatch_tool,
    ToolGuardrails,
    ToolPolicy,
    PolicyAction,
    create_default_guardrails,
)

# Memory exports
from .memory import (
    MemoryType,
    MemoryEntry,
    MemoryStore,
    InMemoryMemoryStore,
    MemoryManager,
)

# Skills exports
from .skills import (
    SkillParameter,
    SkillDefinition,
    SkillRegistry,
    SkillExecutor,
    get_skill_registry,
    register_skill,
)

# Delegation exports
from .delegation import (
    DelegationStatus,
    DelegationTask,
    DelegationManager,
    Workflow,
    WorkflowStep,
    WorkflowExecutor,
)

# Persistence exports
from .persistence import (
    PersistenceConfig,
    PersistenceBackend,
    SQLiteBackend,
    FileBackend,
    MemoryBackend,
    PersistenceManager,
)

# Credentials exports
from .credentials import (
    Credential,
    CredentialStore,
    EnvironmentCredentialStore,
    FileCredentialStore,
    KeyringCredentialStore,
    CredentialManager,
    get_credential_manager,
    get_credential,
    require_credential,
)

# Security exports
from .security import (
    SecurityPolicy,
    ValidationRule,
    InputValidator,
    ContentFilter,
    RateLimiter,
    validate_input,
    sanitize_input,
    filter_content,
    detect_sensitive_content,
    check_rate_limit,
)

# Scheduler exports
from .scheduler import (
    TaskStatus,
    ScheduledTask,
    Scheduler,
    get_scheduler,
    schedule_task,
)

# Protocols exports
from .protocols import (
    MessageType,
    ProtocolVersion,
    ProtocolMessage,
    ProtocolHandler,
    AgentProtocol,
)

# Browser exports
from .browser import (
    BrowserConfig,
    BrowserSession,
    Browser,
    BrowserTool,
)

# Telemetry exports
from .telemetry import (
    setup_logging,
    get_logger,
    set_trace_context,
    get_trace_context,
    trace_event,
    trace_span,
    register_health_check,
    run_health_checks,
)

# API exports
from .api import create_app, run_server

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