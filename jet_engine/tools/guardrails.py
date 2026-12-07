"""JET ENGINE tool guardrails.

Provides security policies and validation for tool execution.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from enum import Enum
from typing import Any

from ..telemetry import trace_event


class PolicyAction(Enum):
    """Action to take when policy is violated."""

    ALLOW = "allow"
    DENY = "deny"
    REQUIRE_APPROVAL = "require_approval"
    LOG_ONLY = "log_only"


@dataclass
class ToolPolicy:
    """Policy for a specific tool or category."""

    name: str
    tools: list[str] = field(default_factory=list)  # Empty = all tools
    categories: list[str] = field(default_factory=list)  # Empty = all categories
    action: PolicyAction = PolicyAction.ALLOW
    conditions: dict[str, Any] = field(default_factory=dict)
    metadata: dict[str, Any] = field(default_factory=dict)

    def matches(self, tool_name: str, category: str) -> bool:
        """Check if policy matches a tool."""
        if self.tools and tool_name not in self.tools:
            return False
        if self.categories and category not in self.categories:
            return False
        return True

    def evaluate(self, tool_name: str, category: str, arguments: dict[str, Any]) -> PolicyAction:
        """Evaluate policy for a tool call."""
        if not self.matches(tool_name, category):
            return PolicyAction.ALLOW

        # Check conditions
        for key, expected in self.conditions.items():
            if key not in arguments:
                continue
            actual = arguments[key]
            if isinstance(expected, dict):
                # Complex condition
                if "equals" in expected and actual != expected["equals"]:
                    return PolicyAction.DENY
                if "not_equals" in expected and actual == expected["not_equals"]:
                    return PolicyAction.DENY
                if "in" in expected and actual not in expected["in"]:
                    return PolicyAction.DENY
                if "not_in" in expected:
                    # not_in specifies values that are EXCEPTIONS to the policy
                    # If actual IS in the not_in list, allow it (override policy)
                    if actual in expected["not_in"]:
                        return PolicyAction.ALLOW
                    # If actual is NOT in the not_in list, deny it
                    return PolicyAction.DENY
            elif actual != expected:
                return PolicyAction.DENY

        return self.action


class ToolGuardrails:
    """Enforces tool execution policies."""

    def __init__(self):
        self._policies: list[ToolPolicy] = []
        self._default_action = PolicyAction.ALLOW

    def add_policy(self, policy: ToolPolicy) -> None:
        """Add a policy."""
        self._policies.append(policy)

    def remove_policy(self, name: str) -> bool:
        """Remove a policy by name."""
        for i, policy in enumerate(self._policies):
            if policy.name == name:
                del self._policies[i]
                return True
        return False

    def set_default_action(self, action: PolicyAction) -> None:
        """Set default action for unmatched policies."""
        self._default_action = action

    def check_tool(
        self,
        tool_name: str,
        category: str,
        arguments: dict[str, Any],
    ) -> tuple[PolicyAction, str | None]:
        """Check if tool execution is allowed."""
        for policy in self._policies:
            action = policy.evaluate(tool_name, category, arguments)
            if action != PolicyAction.ALLOW:
                trace_event(
                    "guardrails.policy_match",
                    policy=policy.name,
                    tool=tool_name,
                    action=action.value,
                )
                return action, policy.name

        return self._default_action, None

    async def enforce(
        self,
        tool_name: str,
        category: str,
        arguments: dict[str, Any],
        approval_callback: Callable | None = None,
    ) -> tuple[bool, str | None]:
        """Enforce guardrails, optionally requesting approval."""
        action, policy_name = self.check_tool(tool_name, category, arguments)

        if action == PolicyAction.ALLOW:
            return True, None

        if action == PolicyAction.LOG_ONLY:
            trace_event("guardrails.log_only", tool=tool_name, policy=policy_name)
            return True, None

        if action == PolicyAction.DENY:
            error = f"Tool '{tool_name}' denied by policy '{policy_name}'"
            trace_event("guardrails.denied", tool=tool_name, policy=policy_name)
            return False, error

        if action == PolicyAction.REQUIRE_APPROVAL:
            if approval_callback:
                approved = await approval_callback(tool_name, arguments, policy_name)
                if approved:
                    trace_event("guardrails.approved", tool=tool_name, policy=policy_name)
                    return True, None
            error = f"Tool '{tool_name}' requires approval (policy: '{policy_name}')"
            trace_event("guardrails.approval_required", tool=tool_name, policy=policy_name)
            return False, error

        return True, None


def create_default_guardrails() -> ToolGuardrails:
    """Create default guardrails with common policies."""
    guardrails = ToolGuardrails()

    # Deny dangerous tools by default
    guardrails.add_policy(ToolPolicy(
        name="deny_dangerous",
        tools=["exec", "eval", "shell", "system", "subprocess"],
        action=PolicyAction.DENY,
    ))

    # Require approval for file operations
    guardrails.add_policy(ToolPolicy(
        name="approve_file_ops",
        tools=["file_write", "file_delete", "file_move"],
        action=PolicyAction.REQUIRE_APPROVAL,
    ))

    # Require approval for network operations
    guardrails.add_policy(ToolPolicy(
        name="approve_network",
        categories=["network", "http", "api"],
        action=PolicyAction.REQUIRE_APPROVAL,
    ))

    # Allow all other tools
    guardrails.set_default_action(PolicyAction.ALLOW)

    return guardrails


__all__ = [
    "PolicyAction",
    "ToolPolicy",
    "ToolGuardrails",
    "create_default_guardrails",
]
