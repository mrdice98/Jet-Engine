"""Skill Marketplace - Built-in skill catalog and marketplace integration."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Optional

from .definition import SkillDefinition, SkillDependency, SkillParameter
from ..telemetry import trace_event


@dataclass
class MarketplaceSkill:
    """A skill available in the marketplace."""
    skill_id: str
    name: str
    version: str
    description: str
    author: str
    category: str
    tags: list[str] = field(default_factory=list)
    downloads: int = 0
    rating: float = 0.0
    verified: bool = False
    price: float = 0.0  # 0 = free
    manifest_url: str = ""


class SkillMarketplace:
    """Manages skill marketplace - built-in catalog and remote marketplace."""
    
    def __init__(self, marketplace_url: str = "https://api.jet-engine.ai/skills"):
        self.marketplace_url = marketplace_url
        self._catalog: dict[str, MarketplaceSkill] = {}
        self._initialize_builtin_catalog()
    
    def _initialize_builtin_catalog(self) -> None:
        """Initialize built-in skill catalog."""
        builtin_skills = [
            MarketplaceSkill(
                skill_id="jet-engine.web-search",
                name="Web Search",
                version="1.0.0",
                description="Search the web for information",
                author="JET ENGINE Team",
                category="research",
                tags=["search", "web", "research"],
                verified=True,
            ),
            MarketplaceSkill(
                skill_id="jet-engine.code-analysis",
                name="Code Analysis",
                version="1.0.0",
                description="Analyze code for bugs, complexity, and best practices",
                author="JET ENGINE Team",
                category="development",
                tags=["code", "analysis", "linting"],
                verified=True,
            ),
            MarketplaceSkill(
                skill_id="jet-engine.market-data",
                name="Market Data",
                version="1.0.0",
                description="Fetch real-time and historical market data",
                author="JET ENGINE Team",
                category="finance",
                tags=["market", "trading", "data"],
                verified=True,
            ),
            MarketplaceSkill(
                skill_id="jet-engine.email-sender",
                name="Email Sender",
                version="1.0.0",
                description="Send emails via SMTP or API",
                author="JET ENGINE Team",
                category="communication",
                tags=["email", "smtp", "notification"],
                verified=True,
            ),
            MarketplaceSkill(
                skill_id="jet-engine.file-operations",
                name="File Operations",
                version="1.0.0",
                description="Read, write, and manipulate files",
                author="JET ENGINE Team",
                category="utility",
                tags=["file", "io", "utility"],
                verified=True,
            ),
            MarketplaceSkill(
                skill_id="jet-engine.data-analysis",
                name="Data Analysis",
                version="1.0.0",
                description="Analyze and visualize data",
                author="JET ENGINE Team",
                category="analytics",
                tags=["data", "analysis", "visualization"],
                verified=True,
            ),
        ]
        
        for skill in builtin_skills:
            self._catalog[skill.skill_id] = skill
    
    def get_skill(self, skill_id: str) -> Optional[MarketplaceSkill]:
        """Get a skill from the marketplace."""
        return self._catalog.get(skill_id)
    
    def search_skills(
        self,
        query: str = "",
        category: Optional[str] = None,
        tags: Optional[list[str]] = None,
        verified_only: bool = False,
    ) -> list[MarketplaceSkill]:
        """Search skills in the marketplace."""
        results = list(self._catalog.values())
        
        if query:
            query_lower = query.lower()
            results = [
                s for s in results
                if query_lower in s.name.lower() or query_lower in s.description.lower()
            ]
        
        if category:
            results = [s for s in results if s.category == category]
        
        if tags:
            results = [s for s in results if any(tag in s.tags for tag in tags)]
        
        if verified_only:
            results = [s for s in results if s.verified]
        
        # Sort by relevance (verified first, then downloads, then rating)
        results.sort(key=lambda s: (s.verified, s.downloads, s.rating), reverse=True)
        
        return results
    
    def list_categories(self) -> list[str]:
        """List all categories."""
        return sorted(set(s.category for s in self._catalog.values()))
    
    def get_categories(self) -> dict[str, int]:
        """Get category counts."""
        counts = {}
        for skill in self._catalog.values():
            counts[skill.category] = counts.get(skill.category, 0) + 1
        return counts
    
    async def install_skill(
        self,
        skill_id: str,
        installer,  # SkillInstaller instance
        version: Optional[str] = None,
    ) -> SkillDefinition:
        """Install a skill from marketplace."""
        skill_info = self.get_skill(skill_id)
        if not skill_info:
            raise ValueError(f"Skill not found in marketplace: {skill_id}")
        
        # In a real implementation, this would download from marketplace
        # For now, we'll create a basic skill definition
        skill = SkillDefinition(
            skill_id=skill_info.skill_id,
            name=skill_info.name,
            version=skill_info.version,
            description=skill_info.description,
            category=skill_info.category,
            author=skill_info.author,
            tags=skill_info.tags,
            # Function would be loaded from downloaded package
        )
        
        trace_event("skill_marketplace_install", skill_id=skill_id)
        return skill
    
    def add_to_catalog(self, skill: MarketplaceSkill) -> None:
        """Add a skill to the local catalog."""
        self._catalog[skill.skill_id] = skill
    
    def remove_from_catalog(self, skill_id: str) -> bool:
        """Remove a skill from the local catalog."""
        if skill_id in self._catalog:
            del self._catalog[skill_id]
            return True
        return False
    
    def get_stats(self) -> dict[str, Any]:
        """Get marketplace statistics."""
        return {
            "total_skills": len(self._catalog),
            "verified_skills": sum(1 for s in self._catalog.values() if s.verified),
            "categories": self.get_categories(),
            "total_downloads": sum(s.downloads for s in self._catalog.values()),
        }


def create_builtin_skills() -> list[SkillDefinition]:
    """Create built-in skill definitions that are always available."""
    skills = []
    
    # Web search skill
    skills.append(SkillDefinition(
        skill_id="jet-engine.web-search",
        name="Web Search",
        version="1.0.0",
        description="Search the web for information",
        function=None,  # Would be implemented with actual search
        parameters=[
            SkillParameter("query", "string", "Search query", True),
            SkillParameter("max_results", "integer", "Maximum results", False, 10),
        ],
        required_tools=["web_search"],
        category="research",
        tags=["search", "web"],
        author="JET ENGINE Team",
    ))
    
    # Code execution skill
    skills.append(SkillDefinition(
        skill_id="jet-engine.code-execution",
        name="Code Execution",
        version="1.0.0",
        description="Execute code in a sandboxed environment",
        function=None,
        parameters=[
            SkillParameter("code", "string", "Code to execute", True),
            SkillParameter("language", "string", "Programming language", False, "python"),
        ],
        required_tools=["code_executor"],
        required_permissions=[
            {"name": "code_execution", "description": "Execute arbitrary code", "required": True},
        ],
        category="development",
        tags=["code", "execution", "sandbox"],
        author="JET ENGINE Team",
    ))
    
    # File operations skill
    skills.append(SkillDefinition(
        skill_id="jet-engine.file-operations",
        name="File Operations",
        version="1.0.0",
        description="Read, write, and manipulate files",
        function=None,
        parameters=[
            SkillParameter("operation", "string", "Operation (read/write/list/delete)", True),
            SkillParameter("path", "string", "File path", True),
            SkillParameter("content", "string", "Content for write", False),
        ],
        required_tools=["file_read", "file_write", "file_list"],
        required_permissions=[
            {"name": "file_read", "description": "Read files", "required": False},
            {"name": "file_write", "description": "Write files", "required": False},
        ],
        category="utility",
        tags=["file", "io"],
        author="JET ENGINE Team",
    ))
    
    # Data analysis skill
    skills.append(SkillDefinition(
        skill_id="jet-engine.data-analysis",
        name="Data Analysis",
        version="1.0.0",
        description="Analyze and visualize data",
        function=None,
        parameters=[
            SkillParameter("data", "object", "Data to analyze", True),
            SkillParameter("analysis_type", "string", "Type of analysis", True),
        ],
        required_tools=["pandas", "numpy", "matplotlib"],
        category="analytics",
        tags=["data", "analysis", "visualization"],
        author="JET ENGINE Team",
    ))
    
    return skills