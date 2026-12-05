"""Semantic Memory - Fact extraction and knowledge retrieval."""

from __future__ import annotations

import uuid
import json
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Optional

from .base import MemoryEntry, MemoryType
from ..telemetry import trace_event, trace_span


@dataclass
class SemanticFact:
    """A semantic fact extracted from conversations or documents."""
    
    fact_id: str
    subject: str
    predicate: str
    object: str
    confidence: float = 1.0
    source: str = "extracted"  # extracted, user_provided, inferred
    evidence: list[str] = field(default_factory=list)  # Source text snippets
    tags: list[str] = field(default_factory=list)
    created_at: datetime = field(default_factory=datetime.utcnow)
    updated_at: datetime = field(default_factory=datetime.utcnow)
    metadata: dict[str, Any] = field(default_factory=dict)
    
    def to_triple(self) -> tuple[str, str, str]:
        """Return as (subject, predicate, object) triple."""
        return (self.subject, self.predicate, self.object)
    
    def to_natural_language(self) -> str:
        """Convert to natural language sentence."""
        return f"{self.subject} {self.predicate} {self.object}"
    
    def to_memory_entry(self) -> MemoryEntry:
        """Convert to a MemoryEntry for storage."""
        content = self.to_natural_language()
        if self.evidence:
            content += f"\nEvidence: {'; '.join(self.evidence)}"
        
        return MemoryEntry(
            memory_id=self.fact_id,
            memory_type=MemoryType.SEMANTIC,
            content=content,
            metadata={
                "subject": self.subject,
                "predicate": self.predicate,
                "object": self.object,
                "confidence": self.confidence,
                "source": self.source,
                "evidence": self.evidence,
            },
            tags=self.tags,
            importance=self.confidence,
            created_at=self.created_at,
        )
    
    @classmethod
    def from_memory_entry(cls, entry: MemoryEntry) -> SemanticFact:
        """Create SemanticFact from MemoryEntry."""
        return cls(
            fact_id=entry.memory_id,
            subject=entry.metadata.get("subject", ""),
            predicate=entry.metadata.get("predicate", ""),
            object=entry.metadata.get("object", ""),
            confidence=entry.metadata.get("confidence", 1.0),
            source=entry.metadata.get("source", "extracted"),
            evidence=entry.metadata.get("evidence", []),
            tags=entry.tags,
            created_at=entry.created_at,
            updated_at=entry.metadata.get("updated_at", entry.created_at),
        )


class SemanticMemory:
    """Manages semantic memories - structured facts with confidence scores."""
    
    def __init__(self, store, agent=None):
        self.store = store
        self.agent = agent
        self._fact_index: dict[str, SemanticFact] = {}
    
    async def add_fact(
        self,
        subject: str,
        predicate: str,
        object: str,
        confidence: float = 1.0,
        source: str = "extracted",
        evidence: Optional[list[str]] = None,
        tags: Optional[list[str]] = None,
        metadata: Optional[dict[str, Any]] = None,
    ) -> SemanticFact:
        """Add a new semantic fact."""
        fact = SemanticFact(
            fact_id=str(uuid.uuid4()),
            subject=subject,
            predicate=predicate,
            object=object,
            confidence=confidence,
            source=source,
            evidence=evidence or [],
            tags=tags or [],
            metadata=metadata or {},
        )
        
        entry = fact.to_memory_entry()
        await self.store.add(entry)
        self._fact_index[fact.fact_id] = fact
        
        trace_event("fact_added", fact_id=fact.fact_id, triple=fact.to_triple())
        return fact
    
    async def get_fact(self, fact_id: str) -> Optional[SemanticFact]:
        """Get a fact by ID."""
        if fact_id in self._fact_index:
            return self._fact_index[fact_id]
        
        entry = await self.store.get(fact_id)
        if entry and entry.memory_type == MemoryType.SEMANTIC:
            fact = SemanticFact.from_memory_entry(entry)
            self._fact_index[fact_id] = fact
            return fact
        return None
    
    async def search_facts(
        self,
        query: str,
        limit: int = 10,
        subject: Optional[str] = None,
        predicate: Optional[str] = None,
        min_confidence: float = 0.0,
    ) -> list[SemanticFact]:
        """Search facts."""
        entries = await self.store.search(query, MemoryType.SEMANTIC, limit * 2)
        
        facts = []
        for entry in entries:
            fact = SemanticFact.from_memory_entry(entry)
            
            # Apply filters
            if subject and subject.lower() not in fact.subject.lower():
                continue
            if predicate and predicate.lower() not in fact.predicate.lower():
                continue
            if fact.confidence < min_confidence:
                continue
            
            facts.append(fact)
            if len(facts) >= limit:
                break
        
        # Sort by confidence
        facts.sort(key=lambda f: f.confidence, reverse=True)
        return facts
    
    async def get_facts_about(self, subject: str, limit: int = 20) -> list[SemanticFact]:
        """Get all facts about a subject."""
        return await self.search_facts(subject, limit=limit, subject=subject)
    
    async def extract_facts_from_text(self, text: str, source: str = "conversation") -> list[SemanticFact]:
        """Extract facts from text using LLM."""
        if not self.agent:
            return []
        
        prompt = f"""Extract factual statements from the following text as subject-predicate-object triples.

Text: {text}

Return a JSON array of facts, each with:
- subject: The entity the fact is about
- predicate: The relationship (e.g., "is", "has", "works at", "located in")
- object: The value or entity
- confidence: 0.0 to 1.0
- evidence: The exact text snippet supporting this fact

Example:
[
  {{"subject": "Apple", "predicate": "is", "object": "a technology company", "confidence": 0.95, "evidence": ["Apple is a technology company"]}},
  {{"subject": "Apple", "predicate": "headquartered in", "object": "Cupertino, California", "confidence": 0.9, "evidence": ["Apple is headquartered in Cupertino, California"]}}
]

Return ONLY the JSON array."""
        
        try:
            from ..providers import ChatCompletionRequest, ChatMessage
            
            request = ChatCompletionRequest(
                model=self.agent.config.default_model,
                messages=[
                    ChatMessage(role="system", content="You are a precise fact extractor. Output only valid JSON."),
                    ChatMessage(role="user", content=prompt),
                ],
                temperature=0.1,
                max_tokens=2000,
            )
            
            completion = await self.agent.provider.chat_completion(request)
            
            if completion.choices:
                content = completion.choices[0].get("message", {}).get("content", "[]")
                facts_data = json.loads(content)
                
                facts = []
                for fact_data in facts_data:
                    fact = await self.add_fact(
                        subject=fact_data["subject"],
                        predicate=fact_data["predicate"],
                        object=fact_data["object"],
                        confidence=fact_data.get("confidence", 0.8),
                        source=source,
                        evidence=fact_data.get("evidence", []),
                    )
                    facts.append(fact)
                
                return facts
        
        except Exception as e:
            trace_event("fact_extraction_error", error=str(e))
        
        return []
    
    async def merge_facts(self, fact_id1: str, fact_id2: str) -> Optional[SemanticFact]:
        """Merge two similar facts, keeping the higher confidence one."""
        fact1 = await self.get_fact(fact_id1)
        fact2 = await self.get_fact(fact_id2)
        
        if not fact1 or not fact2:
            return None
        
        # Check if they're about the same subject-predicate
        if (fact1.subject.lower() == fact2.subject.lower() and 
            fact1.predicate.lower() == fact2.predicate.lower()):
            
            # Keep higher confidence, merge evidence
            if fact1.confidence >= fact2.confidence:
                keeper, remove = fact1, fact2
            else:
                keeper, remove = fact2, fact1
            
            keeper.evidence.extend(remove.evidence)
            keeper.confidence = max(keeper.confidence, remove.confidence)
            keeper.updated_at = datetime.utcnow()
            
            # Update in store
            await self.store.add(keeper.to_memory_entry())
            await self.store.delete(remove.fact_id)
            
            # Update index
            self._fact_index[keeper.fact_id] = keeper
            if remove.fact_id in self._fact_index:
                del self._fact_index[remove.fact_id]
            
            trace_event("facts_merged", kept=keeper.fact_id, removed=remove.fact_id)
            return keeper
        
        return None