"""JET ENGINE agent delegation.

Enables multi-agent workflows and task delegation.
This module re-exports the enhanced agents module.
"""

from ..agents import (
    # Agent Communication
    AgentCapability,
    AgentCommunicator,
    AgentInfo,
    AgentMessage,
    AgentRegistry,
    AuditEntry,
    AuditEventType,
    DelegationAudit,
    DelegationEdge,
    DelegationManager,
    DelegationPermission,
    DelegationPermissions,
    DelegationPolicy,
    # Delegation (enhanced)
    DelegationStatus,
    DelegationTask,
    LoopPrevention,
    MessagePriority,
    MessageType,
    Workflow,
    WorkflowExecutor,
    WorkflowStep,
    create_agent_communicator,
    create_agent_registry,
    create_default_permissions,
    create_delegation_audit,
)

__all__ = [
    # Delegation
    "DelegationStatus",
    "DelegationTask",
    "DelegationManager",
    "Workflow",
    "WorkflowStep",
    "WorkflowExecutor",
    # Agent Communication
    "AgentCapability",
    "AgentInfo",
    "AgentRegistry",
    "create_agent_registry",
    "AgentMessage",
    "MessageType",
    "MessagePriority",
    "AgentCommunicator",
    "create_agent_communicator",
    "DelegationPermission",
    "DelegationPolicy",
    "DelegationPermissions",
    "create_default_permissions",
    "LoopPrevention",
    "DelegationEdge",
    "DelegationAudit",
    "AuditEntry",
    "AuditEventType",
    "create_delegation_audit",
]
