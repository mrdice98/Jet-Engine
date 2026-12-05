"""Skill Validator - Validates skill definitions and security."""

from __future__ import annotations

import ast
import inspect
from dataclasses import dataclass, field
from typing import Any, Callable, Optional

from .definition import SkillDefinition, SkillParameter
from ..telemetry import trace_event


@dataclass
class ValidationResult:
    """Result of skill validation."""
    valid: bool
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    info: list[str] = field(default_factory=list)


class SkillValidator:
    """Validates skill definitions for correctness and security."""
    
    def __init__(self, strict: bool = True):
        self.strict = strict
        self._allowed_imports = {
            "json", "os", "sys", "pathlib", "datetime", "typing",
            "dataclasses", "enum", "collections", "itertools",
            "functools", "re", "hashlib", "base64", "uuid",
            "asyncio", "aiohttp", "requests", "pydantic",
        }
        self._blocked_functions = {
            "eval", "exec", "compile", "__import__",
            "open", "os.system", "subprocess.run", "subprocess.Popen",
        }
    
    def validate(self, skill: SkillDefinition) -> ValidationResult:
        """Validate a skill definition."""
        errors = []
        warnings = []
        info = []
        
        # Basic validation
        basic_errors = skill.validate()
        errors.extend(basic_errors)
        
        # Validate function if present
        if skill.function:
            func_result = self._validate_function(skill.function)
            errors.extend(func_result.errors)
            warnings.extend(func_result.warnings)
            info.extend(func_result.info)
        
        # Validate entry point if present
        if skill.entry_point:
            entry_result = self._validate_entry_point(skill.entry_point)
            errors.extend(entry_result.errors)
            warnings.extend(entry_result.warnings)
        
        # Validate schemas
        if skill.input_schema:
            schema_errors = self._validate_json_schema(skill.input_schema, "input_schema")
            errors.extend(schema_errors)
        
        if skill.output_schema:
            schema_errors = self._validate_json_schema(skill.output_schema, "output_schema")
            errors.extend(schema_errors)
        
        # Validate dependencies
        for dep in skill.dependencies:
            if dep.version != "*" and not self._is_valid_version_constraint(dep.version):
                warnings.append(f"Dependency {dep.name} has unusual version constraint: {dep.version}")
        
        # Validate permissions
        for perm in skill.required_permissions:
            if not perm.name or not perm.description:
                errors.append(f"Invalid permission: {perm}")
        
        # Check for security issues
        security_warnings = self._check_security(skill)
        warnings.extend(security_warnings)
        
        valid = len(errors) == 0
        
        if not valid:
            trace_event("skill_validation_failed", skill_id=skill.skill_id, errors=errors)
        else:
            trace_event("skill_validated", skill_id=skill.skill_id, warnings=len(warnings))
        
        return ValidationResult(
            valid=valid,
            errors=errors,
            warnings=warnings,
            info=info,
        )
    
    def _validate_function(self, func: Callable) -> ValidationResult:
        """Validate a skill function."""
        errors = []
        warnings = []
        info = []
        
        try:
            source = inspect.getsource(func)
        except Exception:
            warnings.append("Could not inspect function source")
            return ValidationResult(valid=True, warnings=warnings)
        
        # Parse AST
        try:
            tree = ast.parse(source)
        except SyntaxError as e:
            errors.append(f"Syntax error in function: {e}")
            return ValidationResult(valid=False, errors=errors)
        
        # Check for blocked constructs
        for node in ast.walk(tree):
            # Check imports
            if isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name not in self._allowed_imports:
                        if self.strict:
                            errors.append(f"Import not allowed: {alias.name}")
                        else:
                            warnings.append(f"Potentially unsafe import: {alias.name}")
            
            elif isinstance(node, ast.ImportFrom):
                if node.module and node.module not in self._allowed_imports:
                    if self.strict:
                        errors.append(f"Import from not allowed: {node.module}")
                    else:
                        warnings.append(f"Potentially unsafe import from: {node.module}")
            
            # Check function calls
            elif isinstance(node, ast.Call):
                if isinstance(node.func, ast.Name):
                    if node.func.id in self._blocked_functions:
                        errors.append(f"Blocked function call: {node.func.id}")
                elif isinstance(node.func, ast.Attribute):
                    # Check for os.system, subprocess.run, etc.
                    full_name = self._get_attribute_name(node.func)
                    if full_name in self._blocked_functions:
                        errors.append(f"Blocked function call: {full_name}")
        
        # Check function signature matches parameters
        sig = inspect.signature(func)
        param_names = set(sig.parameters.keys())
        skill_param_names = {p.name for p in skill.parameters}
        
        # Required parameters in skill must be in function
        required_skill_params = {p.name for p in skill.parameters if p.required}
        missing = required_skill_params - param_names
        if missing:
            errors.append(f"Function missing required parameters: {missing}")
        
        # Function parameters not in skill (extra context params)
        extra = param_names - skill_param_names - {"context", "kwargs", "args"}
        if extra:
            info.append(f"Function has extra parameters: {extra}")
        
        return ValidationResult(
            valid=len(errors) == 0,
            errors=errors,
            warnings=warnings,
            info=info,
        )
    
    def _get_attribute_name(self, node: ast.Attribute) -> str:
        """Get full attribute name (e.g., os.system)."""
        parts = []
        while isinstance(node, ast.Attribute):
            parts.append(node.attr)
            node = node.value
        if isinstance(node, ast.Name):
            parts.append(node.id)
        return ".".join(reversed(parts))
    
    def _validate_entry_point(self, entry_point: str) -> ValidationResult:
        """Validate entry point format."""
        errors = []
        warnings = []
        
        if ":" not in entry_point:
            errors.append("Entry point must be in format 'module:function'")
        
        module_part, func_part = entry_point.split(":", 1)
        
        if not module_part or not func_part:
            errors.append("Entry point must have both module and function")
        
        # Check if module exists
        try:
            __import__(module_part.replace("/", ".").replace(".py", ""))
        except ImportError:
            warnings.append(f"Module {module_part} not currently importable")
        
        return ValidationResult(
            valid=len(errors) == 0,
            errors=errors,
            warnings=warnings,
        )
    
    def _validate_json_schema(self, schema: dict[str, Any], name: str) -> list[str]:
        """Validate JSON schema."""
        errors = []
        
        if not isinstance(schema, dict):
            errors.append(f"{name} must be a dictionary")
            return errors
        
        if "type" not in schema:
            errors.append(f"{name} must have a 'type' field")
        
        valid_types = {"object", "array", "string", "number", "integer", "boolean", "null"}
        if schema.get("type") not in valid_types:
            errors.append(f"{name} has invalid type: {schema.get('type')}")
        
        # If object, check properties
        if schema.get("type") == "object":
            if "properties" in schema and not isinstance(schema["properties"], dict):
                errors.append(f"{name} properties must be a dictionary")
        
        return errors
    
    def _is_valid_version_constraint(self, constraint: str) -> bool:
        """Check if version constraint is valid."""
        # Basic check for semver constraints
        valid_prefixes = ["^", "~", ">=", "<=", ">", "<", "=", ""]
        return any(constraint.startswith(p) for p in valid_prefixes)
    
    def _check_security(self, skill: SkillDefinition) -> list[str]:
        """Check for security issues."""
        warnings = []
        
        # Check for overly broad permissions
        for perm in skill.required_permissions:
            if perm.name in ["admin", "root", "system", "*"]:
                warnings.append(f"Skill requests high-privilege permission: {perm.name}")
        
        # Check for unrestricted agent access
        if not skill.allowed_agents and not skill.denied_agents:
            warnings.append("Skill has no agent restrictions (available to all agents)")
        
        # Check for dangerous tool requirements
        dangerous_tools = {"execute_code", "shell", "file_write", "network_request"}
        for tool in skill.required_tools:
            if tool in dangerous_tools:
                warnings.append(f"Skill requires potentially dangerous tool: {tool}")
        
        return warnings