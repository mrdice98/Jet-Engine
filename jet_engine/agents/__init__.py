"""Agent Communication - Inter-agent communication and delegation."""

from .audit import (
    AuditEntry,
    AuditEventType,
    DelegationAudit,
    create_delegation_audit,
)
from .communicator import (
    AgentCommunicator,
    AgentMessage,
    MessagePriority,
    MessageType,
    create_agent_communicator,
)
from .delegation import (
    DelegationManager,
    DelegationStatus,
    DelegationTask,
    Workflow,
    WorkflowExecutor,
    WorkflowStep,
)
from .loop_prevention import (
    DelegationEdge,
    LoopPrevention,
)
from .permissions import (
    DelegationPermission,
    DelegationPermissions,
    DelegationPolicy,
    create_default_permissions,
)
from .registry import (
    AgentCapability,
    AgentInfo,
    AgentRegistry,
    create_agent_registry,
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
