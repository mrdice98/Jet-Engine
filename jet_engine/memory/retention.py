"""Retention Policy - Manages memory lifecycle and expiration."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import Enum
from typing import Any, Callable, Optional

from .base import MemoryEntry, MemoryType, MemoryStore
from ..telemetry import trace_event


class RetentionAction(Enum):
    """Actions to take on expired memories."""
    DELETE = "delete"
    ARCHIVE = "archive"
    COMPRESS = "compress"
    SUMMARIZE = "summarize"


@dataclass
class RetentionRule:
    """A single retention rule."""
    
    name: str
    memory_type: Optional[MemoryType] = None
    tags: list[str] = field(default_factory=list)  # Apply to entries with these tags
    max_age_days: Optional[int] = None
    max_entries: Optional[int] = None
    min_importance: float = 0.0  # Keep entries above this importance
    action: RetentionAction = RetentionAction.DELETE
    archive_store: Optional[MemoryStore] = None  # For ARCHIVE action
    custom_condition: Optional[Callable[[MemoryEntry], bool]] = None
    
    def matches(self, entry: MemoryEntry) -> bool:
        """Check if rule applies to entry."""
        if self.memory_type and entry.memory_type != self.memory_type:
            return False
        
        if self.tags:
            if not any(tag in entry.tags for tag in self.tags):
                return False
        
        if self.max_age_days:
            age = (datetime.utcnow() - entry.created_at).days
            if age < self.max_age_days:
                return False
        
        if entry.importance < self.min_importance:
            return False
        
        if self.custom_condition and not self.custom_condition(entry):
            return False
        
        return True


@dataclass
class RetentionPolicy:
    """Collection of retention rules."""
    
    name: str
    rules: list[RetentionRule] = field(default_factory=list)
    enabled: bool = True
    run_interval_hours: int = 24
    
    def add_rule(self, rule: RetentionRule) -> None:
        self.rules.append(rule)
    
    def get_matching_rules(self, entry: MemoryEntry) -> list[RetentionRule]:
        """Get all rules that match an entry."""
        return [r for r in self.rules if r.matches(entry)]


class RetentionManager:
    """Manages memory retention policies."""
    
    def __init__(self, store: MemoryStore):
        self.store = store
        self._policies: dict[str, RetentionPolicy] = {}
        self._running = False
        self._task: Optional[asyncio.Task] = None
    
    def add_policy(self, policy: RetentionPolicy) -> None:
        """Add a retention policy."""
        self._policies[policy.name] = policy
    
    def remove_policy(self, name: str) -> bool:
        """Remove a retention policy."""
        if name in self._policies:
            del self._policies[name]
            return True
        return False
    
    def get_policy(self, name: str) -> Optional[RetentionPolicy]:
        """Get a retention policy."""
        return self._policies.get(name)
    
    async def start(self) -> None:
        """Start background retention enforcement."""
        if self._running:
            return
        
        self._running = True
        # Find minimum interval
        min_interval = min((p.run_interval_hours for p in self._policies.values()), default=24)
        self._task = asyncio.create_task(self._retention_loop(min_interval))
        trace_event("retention_manager_started", interval_hours=min_interval)
    
    async def stop(self) -> None:
        """Stop background retention enforcement."""
        self._running = False
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
        trace_event("retention_manager_stopped")
    
    async def _retention_loop(self, interval_hours: int) -> None:
        """Background loop for retention enforcement."""
        while self._running:
            try:
                await self.enforce_all()
            except Exception as e:
                trace_event("retention_enforcement_error", error=str(e))
            
            try:
                await asyncio.sleep(interval_hours * 3600)
            except asyncio.CancelledError:
                break
    
    async def enforce_all(self) -> dict[str, int]:
        """Enforce all policies."""
        results = {}
        for name, policy in self._policies.items():
            if policy.enabled:
                count = await self.enforce_policy(name)
                results[name] = count
        return results
    
    async def enforce_policy(self, policy_name: str) -> int:
        """Enforce a specific policy."""
        policy = self._policies.get(policy_name)
        if not policy:
            return 0
        
        # Search for entries that might match
        # This is a simplified approach - in production would use store-specific queries
        all_entries = await self.store.search("", limit=10000)
        
        processed = 0
        for entry in all_entries:
            matching_rules = policy.get_matching_rules(entry)
            if matching_rules:
                # Apply the most restrictive rule (DELETE > ARCHIVE > COMPRESS > SUMMARIZE)
                action_priority = {
                    RetentionAction.DELETE: 4,
                    RetentionAction.ARCHIVE: 3,
                    RetentionAction.COMPRESS: 2,
                    RetentionAction.SUMMARIZE: 1,
                }
                
                best_rule = max(matching_rules, key=lambda r: action_priority.get(r.action, 0))
                await self._apply_action(entry, best_rule)
                processed += 1
        
        trace_event("policy_enforced", policy=policy_name, entries_processed=processed)
        return processed
    
    async def _apply_action(self, entry: MemoryEntry, rule: RetentionRule) -> None:
        """Apply retention action to an entry."""
        if rule.action == RetentionAction.DELETE:
            await self.store.delete(entry.memory_id)
            trace_event("entry_deleted_by_retention", memory_id=entry.memory_id, rule=rule.name)
        
        elif rule.action == RetentionAction.ARCHIVE:
            if rule.archive_store:
                await rule.archive_store.add(entry)
                await self.store.delete(entry.memory_id)
                trace_event("entry_archived", memory_id=entry.memory_id, rule=rule.name)
        
        elif rule.action == RetentionAction.COMPRESS:
            # Compress by reducing content size
            entry.content = entry.content[:500] + "... [compressed]"
            entry.metadata["compressed"] = True
            entry.metadata["compressed_at"] = datetime.utcnow().isoformat()
            await self.store.add(entry)
            trace_event("entry_compressed", memory_id=entry.memory_id, rule=rule.name)
        
        elif rule.action == RetentionAction.SUMMARIZE:
            # Would need summarizer - mark for summarization
            entry.metadata["needs_summarization"] = True
            entry.metadata["summarize_rule"] = rule.name
            await self.store.add(entry)
            trace_event("entry_marked_for_summarization", memory_id=entry.memory_id, rule=rule.name)


def create_default_policies() -> list[RetentionPolicy]:
    """Create default retention policies."""
    policies = []
    
    # Conversation memory - keep for 30 days
    conv_policy = RetentionPolicy(
        name="conversation_retention",
        rules=[
            RetentionRule(
                name="old_conversations",
                memory_type=MemoryType.CONVERSATION,
                max_age_days=30,
                action=RetentionAction.DELETE,
            ),
            RetentionRule(
                name="important_conversations",
                memory_type=MemoryType.CONVERSATION,
                min_importance=0.8,
                action=RetentionAction.ARCHIVE,
            ),
        ],
        run_interval_hours=24,
    )
    policies.append(conv_policy)
    
    # Episodic memory - keep for 90 days
    episodic_policy = RetentionPolicy(
        name="episodic_retention",
        rules=[
            RetentionRule(
                name="old_episodes",
                memory_type=MemoryType.EPISODIC,
                max_age_days=90,
                action=RetentionAction.SUMMARIZE,
            ),
            RetentionRule(
                name="important_episodes",
                memory_type=MemoryType.EPISODIC,
                min_importance=0.7,
                action=RetentionAction.ARCHIVE,
            ),
        ],
        run_interval_hours=24,
    )
    policies.append(episodic_policy)
    
    # Semantic facts - keep indefinitely, but compress low-confidence
    semantic_policy = RetentionPolicy(
        name="semantic_retention",
        rules=[
            RetentionRule(
                name="low_confidence_facts",
                memory_type=MemoryType.SEMANTIC,
                max_age_days=180,
                min_importance=0.3,
                action=RetentionAction.COMPRESS,
            ),
        ],
        run_interval_hours=168,  # Weekly
    )
    policies.append(semantic_policy)
    
    # General cleanup - max entries per type
    general_policy = RetentionPolicy(
        name="general_cleanup",
        rules=[
            RetentionRule(
                name="max_conversations",
                memory_type=MemoryType.CONVERSATION,
                max_entries=5000,
                action=RetentionAction.DELETE,
            ),
            RetentionRule(
                name="max_facts",
                memory_type=MemoryType.FACT,
                max_entries=10000,
                action=RetentionAction.COMPRESS,
            ),
        ],
        run_interval_hours=24,
    )
    policies.append(general_policy)
    
    return policies