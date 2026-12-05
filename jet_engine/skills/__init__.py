"""JET ENGINE skills framework.

Provides reusable skill definitions and execution.
"""

from __future__ import annotations

from .definition import (
    SkillParameter,
    SkillDefinition,
    SkillPermission,
    SkillDependency,
)

from .registry import SkillRegistry, SkillExecutor
from .loader import SkillLoader
from .installer import SkillInstaller, SkillPackage
from .validator import SkillValidator, ValidationResult
from .marketplace import SkillMarketplace, MarketplaceSkill, create_builtin_skills

# Global registry
from .registry import get_skill_registry, register_skill

__all__ = [
    # Core
    "SkillParameter",
    "SkillDefinition",
    "SkillPermission",
    "SkillDependency",
    "SkillRegistry",
    "SkillExecutor",
    "get_skill_registry",
    "register_skill",
    # Loader
    "SkillLoader",
    # Installer
    "SkillInstaller",
    "SkillPackage",
    # Validator
    "SkillValidator",
    "ValidationResult",
    # Marketplace
    "SkillMarketplace",
    "MarketplaceSkill",
    "create_builtin_skills",
]