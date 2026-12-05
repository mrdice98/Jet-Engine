"""Agent Communication - Inter-agent communication and delegation."""

from .registry import (
    AgentCapability,
    AgentInfo,
    AgentRegistry,
    create_agent_registry,
)

from .communicator import (
    AgentMessage,
    MessageType,
    MessagePriority,
    AgentCommunicator,
    create_agent_communicator,
)

from .permissions import (
    DelegationPermission,
    DelegationPolicy,
    DelegationPermissions,
    create_default_permissions,
)

from .loop_prevention import (
    LoopPrevention,
    DelegationEdge,
)

from .audit import (
    DelegationAudit,
    AuditEntry,
    AuditEventType,
    create_delegation_audit,
)

from .delegation import (
    DelegationStatus,
    DelegationTask,
    DelegationManager,
    Workflow,
    WorkflowStep,
    WorkflowExecutor,
)

__all__ = [
    # Registry
    "AgentCapability",
    "AgentInfo",
    "AgentRegistry",
    "create_agent_registry",
    # Communicator
    "AgentMessage",
    "MessageType",
    "MessagePriority",
    "AgentCommunicator",
    "create_agent_communicator",
    # Permissions
    "DelegationPermission",
    "DelegationPolicy",
    "DelegationPermissions",
    "create_default_permissions",
    # Loop Prevention
    "LoopPrevention",
    "DelegationEdge",
    # Audit
    "DelegationAudit",
    "AuditEntry",
    "AuditEventType",
    "create_delegation_audit",
    # Delegation (enhanced)
    "DelegationStatus",
    "DelegationTask",
    "DelegationManager",
    "Workflow",
    "WorkflowStep",
    "WorkflowExecutor",
]