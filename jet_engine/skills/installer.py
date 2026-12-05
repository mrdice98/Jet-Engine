"""Skill Installer - Installs skills from marketplace and local sources."""

from __future__ import annotations

import json
import shutil
import tempfile
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

from .definition import SkillDefinition, SkillDependency
from .loader import SkillLoader
from ..telemetry import trace_event


@dataclass
class SkillPackage:
    """A skill package ready for installation."""
    skill: SkillDefinition
    source_path: Path
    manifest_path: Path
    files: list[Path] = field(default_factory=list)


class SkillInstaller:
    """Installs skills from various sources."""
    
    def __init__(
        self,
        install_dir: str,
        loader: Optional[SkillLoader] = None,
    ):
        self.install_dir = Path(install_dir)
        self.install_dir.mkdir(parents=True, exist_ok=True)
        self.loader = loader or SkillLoader()
        self.loader.add_skill_dir(str(self.install_dir))
        self._installed_skills: dict[str, SkillDefinition] = {}
    
    async def install_from_local(
        self,
        source_path: str,
        skill_id: Optional[str] = None,
    ) -> SkillDefinition:
        """Install skill from local directory or file."""
        source = Path(source_path)
        
        if not source.exists():
            raise FileNotFoundError(f"Source not found: {source_path}")
        
        # If it's a directory, look for skill.json
        if source.is_dir():
            manifest = source / "skill.json"
            if not manifest.exists():
                raise ValueError(f"No skill.json found in {source_path}")
            package = await self._create_package_from_dir(source)
        else:
            # Assume it's a skill.json file
            if source.suffix != ".json":
                raise ValueError(f"Expected skill.json file, got {source.suffix}")
            with open(source) as f:
                manifest = json.load(f)
            package = await self._create_package_from_dir(source.parent)
        
        skill = package.skill
        
        # Override skill_id if provided
        if skill_id:
            skill.skill_id = skill_id
        
        # Validate
        errors = skill.validate()
        if errors:
            raise ValueError(f"Invalid skill: {errors}")
        
        # Check dependencies
        await self._check_dependencies(skill)
        
        # Install
        await self._install_package(package)
        
        # Register with loader
        self._installed_skills[skill.skill_id] = skill
        
        # Call on_install hook
        if skill.on_install:
            try:
                if hasattr(skill.on_install, "__call__"):
                    import asyncio
                    if asyncio.iscoroutinefunction(skill.on_install):
                        await skill.on_install()
                    else:
                        await asyncio.to_thread(skill.on_install)
            except Exception as e:
                trace_event("skill_install_hook_error", skill_id=skill.skill_id, error=str(e))
        
        trace_event("skill_installed", skill_id=skill.skill_id, version=skill.version)
        return skill
    
    async def install_from_url(
        self,
        url: str,
        skill_id: Optional[str] = None,
    ) -> SkillDefinition:
        """Install skill from a URL (zip file or git repo)."""
        # Download to temp directory
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_path = Path(tmpdir)
            
            if url.endswith(".zip"):
                # Download and extract zip
                zip_path = tmp_path / "skill.zip"
                urllib.request.urlretrieve(url, zip_path)
                
                import zipfile
                with zipfile.ZipFile(zip_path, 'r') as zf:
                    zf.extractall(tmp_path / "extracted")
                
                # Find skill.json in extracted
                extracted = tmp_path / "extracted"
                skill_dirs = list(extracted.rglob("skill.json"))
                if not skill_dirs:
                    raise ValueError("No skill.json found in zip")
                
                skill_dir = skill_dirs[0].parent
                return await self.install_from_local(str(skill_dir), skill_id)
            
            elif url.startswith("git@") or url.startswith("https://github.com"):
                # Clone git repo
                import subprocess
                repo_dir = tmp_path / "repo"
                subprocess.run(["git", "clone", url, str(repo_dir)], check=True)
                
                # Find skill.json
                skill_dirs = list(repo_dir.rglob("skill.json"))
                if not skill_dirs:
                    raise ValueError("No skill.json found in repo")
                
                skill_dir = skill_dirs[0].parent
                return await self.install_from_local(str(skill_dir), skill_id)
            
            else:
                raise ValueError(f"Unsupported URL format: {url}")
    
    async def install_from_marketplace(
        self,
        skill_name: str,
        version: Optional[str] = None,
        marketplace_url: str = "https://api.jet-engine.ai/skills",
    ) -> SkillDefinition:
        """Install skill from marketplace."""
        # This would connect to a real marketplace API
        # For now, simulate with a local marketplace
        raise NotImplementedError("Marketplace installation not yet implemented")
    
    async def _create_package_from_dir(self, source_dir: Path) -> SkillPackage:
        """Create skill package from directory."""
        manifest_path = source_dir / "skill.json"
        
        with open(manifest_path) as f:
            manifest = json.load(f)
        
        # Collect all files
        files = list(source_dir.rglob("*"))
        files = [f for f in files if f.is_file()]
        
        skill = SkillDefinition(
            skill_id=manifest["skill_id"],
            name=manifest["name"],
            version=manifest["version"],
            description=manifest["description"],
            long_description=manifest.get("long_description", ""),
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
        
        return SkillPackage(
            skill=skill,
            source_path=source_dir,
            manifest_path=manifest_path,
            files=files,
        )
    
    async def _check_dependencies(self, skill: SkillDefinition) -> None:
        """Check if skill dependencies are satisfied."""
        for dep in skill.dependencies:
            if dep.type == "skill":
                if dep.name not in self._installed_skills:
                    if not dep.optional:
                        raise ValueError(f"Required skill dependency not installed: {dep.name}")
            elif dep.type == "tool":
                # Would check tool registry
                pass
            elif dep.type == "package":
                # Would check Python package
                pass
    
    async def _install_package(self, package: SkillPackage) -> None:
        """Install skill package to install directory."""
        # Create skill directory
        skill_dir = self.install_dir / package.skill.skill_id
        skill_dir.mkdir(parents=True, exist_ok=True)
        
        # Copy all files
        for file_path in package.files:
            rel_path = file_path.relative_to(package.source_path)
            dest = skill_dir / rel_path
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(file_path, dest)
        
        trace_event("skill_files_copied", skill_id=package.skill.skill_id, count=len(package.files))
    
    async def uninstall(self, skill_id: str) -> bool:
        """Uninstall a skill."""
        skill = self._installed_skills.get(skill_id)
        if not skill:
            return False
        
        # Call on_uninstall hook
        if skill.on_uninstall:
            try:
                if hasattr(skill.on_uninstall, "__call__"):
                    import asyncio
                    if asyncio.iscoroutinefunction(skill.on_uninstall):
                        await skill.on_uninstall()
                    else:
                        await asyncio.to_thread(skill.on_uninstall)
            except Exception as e:
                trace_event("skill_uninstall_hook_error", skill_id=skill_id, error=str(e))
        
        # Remove files
        skill_dir = self.install_dir / skill_id
        if skill_dir.exists():
            shutil.rmtree(skill_dir)
        
        del self._installed_skills[skill_id]
        trace_event("skill_uninstalled", skill_id=skill_id)
        return True
    
    async def update(self, skill_id: str) -> SkillDefinition:
        """Update a skill to latest version."""
        # Would check marketplace for updates
        raise NotImplementedError("Skill update not yet implemented")
    
    def list_installed(self) -> list[SkillDefinition]:
        """List installed skills."""
        return list(self._installed_skills.values())
    
    def get_installed(self, skill_id: str) -> Optional[SkillDefinition]:
        """Get installed skill."""
        return self._installed_skills.get(skill_id)