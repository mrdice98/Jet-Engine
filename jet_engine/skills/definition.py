"""Enhanced Skill Definition - Extended skill metadata for Phase 2.5."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Optional

from ..telemetry import trace_event


@dataclass
class SkillParameter:
    """Parameter definition for a skill."""
    name: str
    type: str  # Type string (e.g., "str", "int", "float", "bool", "list", "dict", "any")
    description: str = ""
    required: bool = True
    default: Any = None


@dataclass
class SkillPermission:
    """Permission required by a skill."""
    name: str
    description: str
    required: bool = True


@dataclass
class SkillDependency:
    """Dependency on another skill or package."""
    name: str
    version: str = "*"  # Version constraint
    type: str = "skill"  # skill, package, tool
    optional: bool = False


@dataclass
class SkillDefinition:
    """Enhanced skill definition with full metadata."""
    
    # Core identity
    skill_id: str  # Unique identifier (e.g., "jet-engine.market-analysis")
    name: str  # Human-readable name
    version: str  # Semantic version
    
    # Description
    description: str
    long_description: str = ""
    
    # Execution
    function: Optional[Callable] = None
    entry_point: Optional[str] = None  # Module:function for external skills
    
    # Parameters and returns
    parameters: list[SkillParameter] = field(default_factory=list)
    returns: str = "any"
    input_schema: Optional[dict[str, Any]] = None  # JSON Schema
    output_schema: Optional[dict[str, Any]] = None  # JSON Schema
    
    # Requirements
    required_tools: list[str] = field(default_factory=list)
    required_permissions: list[SkillPermission] = field(default_factory=list)
    dependencies: list[SkillDependency] = field(default_factory=list)
    
    # Agent restrictions
    allowed_agents: list[str] = field(default_factory=list)  # Empty = all agents
    denied_agents: list[str] = field(default_factory=list)
    
    # Metadata
    category: str = "general"
    author: str = ""
    tags: list[str] = field(default_factory=list)
    enabled: bool = True
    metadata: dict[str, Any] = field(default_factory=dict)
    
    # Lifecycle hooks
    on_install: Optional[Callable] = None
    on_uninstall: Optional[Callable] = None
    on_enable: Optional[Callable] = None
    on_disable: Optional[Callable] = None
    
    def to_dict(self) -> dict[str, Any]:
        """Convert to dictionary."""
        return {
            "skill_id": self.skill_id,
            "name": self.name,
            "version": self.version,
            "description": self.description,
            "long_description": self.long_description,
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
            "input_schema": self.input_schema,
            "output_schema": self.output_schema,
            "required_tools": self.required_tools,
            "required_permissions": [
                {"name": p.name, "description": p.description, "required": p.required}
                for p in self.required_permissions
            ],
            "dependencies": [
                {"name": d.name, "version": d.version, "type": d.type, "optional": d.optional}
                for d in self.dependencies
            ],
            "allowed_agents": self.allowed_agents,
            "denied_agents": self.denied_agents,
            "category": self.category,
            "author": self.author,
            "tags": self.tags,
            "enabled": self.enabled,
            "metadata": self.metadata,
        }
    
    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> SkillDefinition:
        """Create from dictionary."""
        return cls(
            skill_id=data["skill_id"],
            name=data["name"],
            version=data["version"],
            description=data["description"],
            long_description=data.get("long_description", ""),
            parameters=[
                SkillParameter(**p) for p in data.get("parameters", [])
            ],
            returns=data.get("returns", "any"),
            input_schema=data.get("input_schema"),
            output_schema=data.get("output_schema"),
            required_tools=data.get("required_tools", []),
            required_permissions=[
                SkillPermission(**p) for p in data.get("required_permissions", [])
            ],
            dependencies=[
                SkillDependency(**d) for d in data.get("dependencies", [])
            ],
            allowed_agents=data.get("allowed_agents", []),
            denied_agents=data.get("denied_agents", []),
            category=data.get("category", "general"),
            author=data.get("author", ""),
            tags=data.get("tags", []),
            enabled=data.get("enabled", True),
            metadata=data.get("metadata", {}),
        )
    
    def is_available_for_agent(self, agent_id: str) -> bool:
        """Check if skill is available for an agent."""
        if not self.enabled:
            return False
        
        if self.denied_agents and agent_id in self.denied_agents:
            return False
        
        if self.allowed_agents and agent_id not in self.allowed_agents:
            return False
        
        return True
    
    def validate(self) -> list[str]:
        """Validate skill definition. Returns list of errors."""
        errors = []
        
        if not self.skill_id:
            errors.append("skill_id is required")
        
        if not self.name:
            errors.append("name is required")
        
        if not self.version:
            errors.append("version is required")
        
        if not self.description:
            errors.append("description is required")
        
        if not self.function and not self.entry_point:
            errors.append("Either function or entry_point must be provided")
        
        # Validate version format (basic semver)
        parts = self.version.split(".")
        if len(parts) != 3:
            errors.append("version must be semantic (major.minor.patch)")
        else:
            try:
                [int(p) for p in parts]
            except ValueError:
                errors.append("version parts must be integers")
        
        return errors