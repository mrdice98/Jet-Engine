"""Skill Loader - Loads skills from files and directories."""

from __future__ import annotations

import importlib.util
import json
import os
import sys
from pathlib import Path
from typing import Any, Optional

from .definition import SkillDefinition, SkillParameter
from ..telemetry import trace_event


class SkillLoader:
    """Loads skills from various sources."""
    
    def __init__(self, skill_dirs: list[str] = None):
        self.skill_dirs = skill_dirs or []
        self._loaded_skills: dict[str, SkillDefinition] = {}
    
    def add_skill_dir(self, path: str) -> None:
        """Add a directory to search for skills."""
        if path not in self.skill_dirs:
            self.skill_dirs.append(path)
    
    def load_from_directory(self, directory: str) -> list[SkillDefinition]:
        """Load all skills from a directory."""
        skills = []
        path = Path(directory)
        
        if not path.exists():
            trace_event("skill_load_dir_not_found", directory=directory)
            return skills
        
        # Look for skill manifest files
        for manifest_file in path.rglob("skill.json"):
            try:
                skill = self.load_from_manifest(manifest_file)
                if skill:
                    skills.append(skill)
            except Exception as e:
                trace_event("skill_load_manifest_error", file=str(manifest_file), error=str(e))
        
        # Look for Python skill files
        for py_file in path.rglob("*.py"):
            if py_file.name.startswith("_"):
                continue
            try:
                skill = self.load_from_python_file(py_file)
                if skill:
                    skills.append(skill)
            except Exception as e:
                trace_event("skill_load_python_error", file=str(py_file), error=str(e))
        
        return skills
    
    def load_from_manifest(self, manifest_path: Path) -> Optional[SkillDefinition]:
        """Load skill from a skill.json manifest file."""
        with open(manifest_path) as f:
            manifest = json.load(f)
        
        # Resolve entry point
        entry_point = manifest.get("entry_point")
        function = None
        
        if entry_point:
            # Load the module and get the function
            module_path = manifest_path.parent / entry_point.split(":")[0]
            if not module_path.suffix:
                module_path = module_path.with_suffix(".py")
            
            if module_path.exists():
                function = self._load_function_from_module(module_path, entry_point.split(":")[1])
        
        # Create skill definition
        skill = SkillDefinition(
            skill_id=manifest["skill_id"],
            name=manifest["name"],
            version=manifest["version"],
            description=manifest["description"],
            long_description=manifest.get("long_description", ""),
            function=function,
            entry_point=entry_point,
            parameters=[
                SkillParameter(**p) for p in manifest.get("parameters", [])
            ],
            returns=manifest.get("returns", "any"),
            input_schema=manifest.get("input_schema"),
            output_schema=manifest.get("output_schema"),
            required_tools=manifest.get("required_tools", []),
            required_permissions=manifest.get("required_permissions", []),
            dependencies=manifest.get("dependencies", []),
            allowed_agents=manifest.get("allowed_agents", []),
            denied_agents=manifest.get("denied_agents", []),
            category=manifest.get("category", "general"),
            author=manifest.get("author", ""),
            tags=manifest.get("tags", []),
            enabled=manifest.get("enabled", True),
            metadata=manifest.get("metadata", {}),
        )
        
        # Validate
        errors = skill.validate()
        if errors:
            trace_event("skill_validation_failed", skill_id=skill.skill_id, errors=errors)
            return None
        
        self._loaded_skills[skill.skill_id] = skill
        trace_event("skill_loaded", skill_id=skill.skill_id, source="manifest")
        return skill
    
    def load_from_python_file(self, file_path: Path) -> Optional[SkillDefinition]:
        """Load skill from a Python file with @register_skill decorator."""
        # Import the module
        module_name = f"skill_{file_path.stem}"
        spec = importlib.util.spec_from_file_location(module_name, file_path)
        
        if not spec or not spec.loader:
            return None
        
        module = importlib.util.module_from_spec(spec)
        sys.modules[module_name] = module
        
        try:
            spec.loader.exec_module(module)
        except Exception as e:
            trace_event("skill_python_import_error", file=str(file_path), error=str(e))
            return None
        
        # Look for skill definitions in the module
        skills = []
        for attr_name in dir(module):
            attr = getattr(module, attr_name)
            if isinstance(attr, SkillDefinition):
                skills.append(attr)
        
        if skills:
            # Return first skill (or could return all)
            skill = skills[0]
            self._loaded_skills[skill.skill_id] = skill
            trace_event("skill_loaded", skill_id=skill.skill_id, source="python")
            return skill
        
        return None
    
    def _load_function_from_module(self, module_path: Path, function_name: str):
        """Load a function from a Python module."""
        module_name = f"skill_{module_path.stem}"
        spec = importlib.util.spec_from_file_location(module_name, module_path)
        
        if not spec or not spec.loader:
            return None
        
        module = importlib.util.module_from_spec(spec)
        sys.modules[module_name] = module
        
        try:
            spec.loader.exec_module(module)
            return getattr(module, function_name, None)
        except Exception:
            return None
    
    def load_all(self) -> list[SkillDefinition]:
        """Load skills from all configured directories."""
        all_skills = []
        for directory in self.skill_dirs:
            skills = self.load_from_directory(directory)
            all_skills.extend(skills)
        return all_skills
    
    def get_loaded_skills(self) -> dict[str, SkillDefinition]:
        """Get all loaded skills."""
        return dict(self._loaded_skills)
    
    def clear(self) -> None:
        """Clear loaded skills."""
        self._loaded_skills.clear()