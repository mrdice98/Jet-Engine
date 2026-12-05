"""JET ENGINE skills framework.

Provides reusable skill definitions and execution.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Optional

from ..telemetry import trace_event


@dataclass
class SkillParameter:
    """Skill parameter definition."""

    name: str
    type: str
    description: str
    required: bool = True
    default: Any = None


@dataclass
class SkillDefinition:
    """Skill definition."""

    name: str
    description: str
    function: Callable
    parameters: list[SkillParameter] = field(default_factory=list)
    returns: str = "any"
    category: str = "general"
    version: str = "1.0.0"
    author: str = ""
    tags: list[str] = field(default_factory=list)
    enabled: bool = True
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        """Convert to dictionary."""
        return {
            "name": self.name,
            "description": self.description,
            "parameters": [
                {
                    "name": p.name,
                    "type": p.type,
                    "description": p.description,
                    "required": p.required,
                    "default": p.default,
                }
                for p in self.parameters
            ],
            "returns": self.returns,
            "category": self.category,
            "version": self.version,
            "author": self.author,
            "tags": self.tags,
            "enabled": self.enabled,
            "metadata": self.metadata,
        }


class SkillRegistry:
    """Registry for managing skills."""

    def __init__(self):
        self._skills: dict[str, SkillDefinition] = {}

    def register(self, skill: SkillDefinition) -> None:
        """Register a skill."""
        self._skills[skill.name] = skill
        trace_event("skill.registered", skill_name=skill.name)

    def register_function(
        self,
        func: Callable,
        name: Optional[str] = None,
        description: Optional[str] = None,
        parameters: Optional[list[SkillParameter]] = None,
        category: str = "general",
        version: str = "1.0.0",
        author: str = "",
        tags: Optional[list[str]] = None,
    ) -> SkillDefinition:
        """Register a function as a skill."""
        skill = SkillDefinition(
            name=name or func.__name__,
            description=description or (func.__doc__ or "").strip(),
            function=func,
            parameters=parameters or [],
            category=category,
            version=version,
            author=author,
            tags=tags or [],
        )
        self.register(skill)
        return skill

    def get(self, name: str) -> Optional[SkillDefinition]:
        """Get a skill by name."""
        return self._skills.get(name)

    def list_skills(
        self,
        category: Optional[str] = None,
        enabled_only: bool = True,
    ) -> list[SkillDefinition]:
        """List all skills."""
        skills = list(self._skills.values())
        if category:
            skills = [s for s in skills if s.category == category]
        if enabled_only:
            skills = [s for s in skills if s.enabled]
        return skills

    def unregister(self, name: str) -> bool:
        """Unregister a skill."""
        if name in self._skills:
            del self._skills[name]
            return True
        return False


class SkillExecutor:
    """Executes skills."""

    def __init__(self, registry: Optional[SkillRegistry] = None):
        self.registry = registry or SkillRegistry()

    async def execute(
        self,
        skill_name: str,
        arguments: dict[str, Any],
        **context,
    ) -> Any:
        """Execute a skill."""
        skill = self.registry.get(skill_name)
        if not skill:
            raise ValueError(f"Skill '{skill_name}' not found")

        if not skill.enabled:
            raise ValueError(f"Skill '{skill_name}' is disabled")

        trace_event("skill.execute.start", skill_name=skill_name)

        try:
            kwargs = {**arguments, **context}
            
            if hasattr(skill.function, "__call__"):
                import asyncio
                if asyncio.iscoroutinefunction(skill.function):
                    result = await skill.function(**kwargs)
                else:
                    result = await asyncio.to_thread(skill.function, **kwargs)
            else:
                raise ValueError(f"Skill '{skill_name}' is not callable")

            trace_event("skill.execute.complete", skill_name=skill_name)
            return result

        except Exception as e:
            trace_event("skill.execute.error", skill_name=skill_name, error=str(e))
            raise


# Global registry
_skill_registry: Optional[SkillRegistry] = None


def get_skill_registry() -> SkillRegistry:
    """Get the global skill registry."""
    global _skill_registry
    if _skill_registry is None:
        _skill_registry = SkillRegistry()
    return _skill_registry


def register_skill(
    func: Callable = None,
    *,
    name: Optional[str] = None,
    description: Optional[str] = None,
    parameters: Optional[list[SkillParameter]] = None,
    category: str = "general",
    version: str = "1.0.0",
    author: str = "",
    tags: Optional[list[str]] = None,
) -> Callable:
    """Decorator to register a function as a skill."""

    def decorator(f: Callable) -> Callable:
        registry = get_skill_registry()
        registry.register_function(f, name, description, parameters, category, version, author, tags)
        return f

    if func is None:
        return decorator
    return decorator(func)


__all__ = [
    "SkillParameter",
    "SkillDefinition",
    "SkillRegistry",
    "SkillExecutor",
    "get_skill_registry",
    "register_skill",
]