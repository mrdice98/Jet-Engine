"""Skill Registry - Manages skill registration and execution."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from typing import Any, Callable, Optional

from .definition import SkillDefinition, SkillParameter
from ..telemetry import trace_event


@dataclass
class SkillRegistry:
    """Registry for managing skill definitions."""
    
    _skills: dict[str, SkillDefinition] = field(default_factory=dict, init=False)
    _executors: dict[str, Callable] = field(default_factory=dict, init=False)
    
    def register(self, definition: SkillDefinition, executor: Optional[Callable] = None) -> None:
        """Register a skill definition and optional executor."""
        self._skills[definition.skill_id] = definition
        if executor:
            self._executors[definition.skill_id] = executor
        trace_event("skill_registered", skill_id=definition.skill_id)
    
    def unregister(self, skill_id: str) -> bool:
        """Unregister a skill."""
        if skill_id in self._skills:
            del self._skills[skill_id]
            self._executors.pop(skill_id, None)
            trace_event("skill_unregistered", skill_id=skill_id)
            return True
        return False
    
    def get(self, skill_id: str) -> Optional[SkillDefinition]:
        """Get a skill definition by ID."""
        return self._skills.get(skill_id)
    
    def list_skills(self, category: Optional[str] = None, enabled_only: bool = True) -> list[SkillDefinition]:
        """List all registered skills, optionally filtered by category."""
        skills = list(self._skills.values())
        if enabled_only:
            skills = [s for s in skills if s.enabled]
        if category:
            skills = [s for s in skills if s.category == category]
        return skills
    
    def get_executor(self, skill_id: str) -> Optional[Callable]:
        """Get the executor for a skill."""
        return self._executors.get(skill_id)
    
    def is_registered(self, skill_id: str) -> bool:
        """Check if a skill is registered."""
        return skill_id in self._skills


class SkillExecutor:
    """Executes registered skills."""
    
    def __init__(self, registry: SkillRegistry):
        self.registry = registry
    
    async def execute(
        self,
        skill_id: str,
        parameters: dict[str, Any],
        context: Optional[dict[str, Any]] = None,
    ) -> Any:
        """Execute a skill by ID with given parameters."""
        definition = self.registry.get(skill_id)
        if not definition:
            raise ValueError(f"Skill not found: {skill_id}")
        
        if not definition.enabled:
            raise ValueError(f"Skill is disabled: {skill_id}")
        
        executor = self.registry.get_executor(skill_id)
        if not executor and not definition.function and not definition.entry_point:
            raise ValueError(f"No executor available for skill: {skill_id}")
        
        trace_event("skill_execution_start", skill_id=skill_id)
        
        try:
            if executor:
                result = await executor(parameters, context) if asyncio.iscoroutinefunction(executor) else executor(parameters, context)
            elif definition.function:
                result = await definition.function(parameters, context) if asyncio.iscoroutinefunction(definition.function) else definition.function(parameters, context)
            else:
                raise ValueError(f"Cannot execute skill {skill_id}: no function or executor")
            
            trace_event("skill_execution_complete", skill_id=skill_id, success=True)
            return result
            
        except Exception as e:
            trace_event("skill_execution_failed", skill_id=skill_id, error=str(e))
            raise


# Global registry instance
_global_registry: Optional[SkillRegistry] = None


def get_skill_registry() -> SkillRegistry:
    """Get the global skill registry."""
    global _global_registry
    if _global_registry is None:
        _global_registry = SkillRegistry()
    return _global_registry


def register_skill(definition: SkillDefinition, executor: Optional[Callable] = None) -> None:
    """Register a skill in the global registry."""
    get_skill_registry().register(definition, executor)