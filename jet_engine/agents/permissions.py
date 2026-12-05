"""Delegation Permissions - Controls agent-to-agent delegation."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Optional

from ..telemetry import trace_event


@dataclass
class DelegationPermission:
    """Permission for a specific delegation."""
    source_agent: str
    target_agent: str
    allowed: bool = True
    max_concurrent: int = 5
    allowed_task_types: list[str] = field(default_factory=list)  # Empty = all
    denied_task_types: list[str] = field(default_factory=list)
    requires_approval: bool = False
    approvers: list[str] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class DelegationPolicy:
    """Global delegation policy for an agent."""
    agent_id: str
    can_delegate: bool = True
    can_receive_delegation: bool = True
    default_max_concurrent: int = 5
    default_requires_approval: bool = False
    default_approvers: list[str] = field(default_factory=list)
    permissions: dict[str, DelegationPermission] = field(default_factory=dict)  # target_agent -> permission
    metadata: dict[str, Any] = field(default_factory=dict)


class DelegationPermissions:
    """Manages delegation permissions between agents."""
    
    def __init__(self):
        self._policies: dict[str, DelegationPolicy] = {}
        self._delegation_counts: dict[str, int] = {}  # source_agent -> active count
    
    def set_policy(self, agent_id: str, policy: DelegationPolicy) -> None:
        """Set delegation policy for an agent."""
        self._policies[agent_id] = policy
        trace_event("delegation_policy_set", agent_id=agent_id)
    
    def get_policy(self, agent_id: str) -> DelegationPolicy:
        """Get delegation policy for an agent."""
        if agent_id not in self._policies:
            # Default permissive policy
            return DelegationPolicy(agent_id=agent_id)
        return self._policies[agent_id]
    
    def add_permission(
        self,
        source_agent: str,
        target_agent: str,
        allowed: bool = True,
        max_concurrent: Optional[int] = None,
        allowed_task_types: Optional[list[str]] = None,
        denied_task_types: Optional[list[str]] = None,
        requires_approval: bool = False,
        approvers: Optional[list[str]] = None,
    ) -> None:
        """Add or update a specific delegation permission."""
        policy = self.get_policy(source_agent)
        
        permission = DelegationPermission(
            source_agent=source_agent,
            target_agent=target_agent,
            allowed=allowed,
            max_concurrent=max_concurrent or policy.default_max_concurrent,
            allowed_task_types=allowed_task_types or [],
            denied_task_types=denied_task_types or [],
            requires_approval=requires_approval or policy.default_requires_approval,
            approvers=approvers or policy.default_approvers,
        )
        
        policy.permissions[target_agent] = permission
        trace_event("delegation_permission_added",
                   source=source_agent,
                   target=target_agent,
                   allowed=allowed)
    
    def remove_permission(self, source_agent: str, target_agent: str) -> bool:
        """Remove a delegation permission."""
        policy = self._policies.get(source_agent)
        if policy and target_agent in policy.permissions:
            del policy.permissions[target_agent]
            trace_event("delegation_permission_removed",
                       source=source_agent,
                       target=target_agent)
            return True
        return False
    
    def check_permission(
        self,
        source_agent: str,
        target_agent: str,
        task_type: Optional[str] = None,
    ) -> tuple[bool, Optional[str]]:
        """
        Check if delegation is permitted.
        
        Returns:
            (allowed, reason_if_denied)
        """
        # Check source policy
        source_policy = self.get_policy(source_agent)
        if not source_policy.can_delegate:
            return False, f"Source agent {source_agent} cannot delegate"
        
        # Check target policy
        target_policy = self.get_policy(target_agent)
        if not target_policy.can_receive_delegation:
            return False, f"Target agent {target_agent} cannot receive delegations"
        
        # Check specific permission
        permission = source_policy.permissions.get(target_agent)
        if not permission:
            # No specific permission, use defaults
            if source_policy.default_requires_approval:
                return False, f"Delegation to {target_agent} requires approval"
            return True, None
        
        if not permission.allowed:
            return False, f"Delegation to {target_agent} explicitly denied"
        
        # Check concurrent limit
        active = self._delegation_counts.get(source_agent, 0)
        if active >= permission.max_concurrent:
            return False, f"Source agent {source_agent} at max concurrent delegations ({permission.max_concurrent})"
        
        # Check task type restrictions
        if task_type:
            if permission.allowed_task_types and task_type not in permission.allowed_task_types:
                return False, f"Task type '{task_type}' not allowed for delegation to {target_agent}"
            if task_type in permission.denied_task_types:
                return False, f"Task type '{task_type}' explicitly denied for delegation to {target_agent}"
        
        # Check approval requirement
        if permission.requires_approval:
            return False, f"Delegation to {target_agent} requires approval"
        
        return True, None
    
    def increment_delegation(self, source_agent: str) -> None:
        """Increment active delegation count."""
        self._delegation_counts[source_agent] = self._delegation_counts.get(source_agent, 0) + 1
    
    def decrement_delegation(self, source_agent: str) -> None:
        """Decrement active delegation count."""
        current = self._delegation_counts.get(source_agent, 0)
        if current > 0:
            self._delegation_counts[source_agent] = current - 1
    
    def get_active_count(self, source_agent: str) -> int:
        """Get active delegation count for an agent."""
        return self._delegation_counts.get(source_agent, 0)
    
    def get_permissions_for_agent(self, agent_id: str) -> dict[str, DelegationPermission]:
        """Get all permissions for an agent."""
        policy = self.get_policy(agent_id)
        return dict(policy.permissions)
    
    def get_stats(self) -> dict[str, Any]:
        """Get permissions statistics."""
        return {
            "policies": len(self._policies),
            "active_delegations": sum(self._delegation_counts.values()),
            "by_agent": {
                agent_id: {
                    "can_delegate": policy.can_delegate,
                    "can_receive": policy.can_receive_delegation,
                    "permissions": len(policy.permissions),
                    "active": self._delegation_counts.get(agent_id, 0),
                }
                for agent_id, policy in self._policies.items()
            }
        }


def create_default_permissions() -> DelegationPermissions:
    """Create default permissions for the four agents."""
    perms = DelegationPermissions()
    
    # LUMA (Trading) - can delegate to others for data
    luma_policy = DelegationPolicy(
        agent_id="LUMA",
        can_delegate=True,
        can_receive_delegation=True,
        default_requires_approval=True,
    )
    perms.set_policy("LUMA", luma_policy)
    
    # INKLING (Marketing) - can delegate to others
    inkling_policy = DelegationPolicy(
        agent_id="INKLING",
        can_delegate=True,
        can_receive_delegation=True,
    )
    perms.set_policy("INKLING", inkling_policy)
    
    # LEXI (Coding) - can delegate to others
    lexi_policy = DelegationPolicy(
        agent_id="LEXI",
        can_delegate=True,
        can_receive_delegation=True,
    )
    perms.set_policy("LEXI", lexi_policy)
    
    # MIDZERO (Personal) - limited delegation
    midzero_policy = DelegationPolicy(
        agent_id="MIDZERO",
        can_delegate=True,
        can_receive_delegation=True,
        default_requires_approval=True,
    )
    perms.set_policy("MIDZERO", midzero_policy)
    
    # Allow LUMA to delegate to INKLING for market reports
    perms.add_permission("LUMA", "INKLING", allowed=True, max_concurrent=3)
    
    # Allow LEXI to delegate to MIDZERO for personal tasks
    perms.add_permission("LEXI", "MIDZERO", allowed=True, max_concurrent=2)
    
    return perms