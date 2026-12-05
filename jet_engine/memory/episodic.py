"""Episodic Memory - Event-based memory with temporal context."""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Optional

from .base import MemoryEntry, MemoryType
from ..telemetry import trace_event


@dataclass
class Episode:
    """An episodic memory - a complete event with context."""
    
    episode_id: str
    title: str
    description: str
    context: dict[str, Any]  # Full context at time of episode
    participants: list[str] = field(default_factory=list)  # Agent IDs involved
    outcome: Optional[str] = None
    tags: list[str] = field(default_factory=list)
    importance: float = 1.0
    created_at: datetime = field(default_factory=datetime.utcnow)
    related_episodes: list[str] = field(default_factory=list)  # Episode IDs
    
    def to_memory_entry(self) -> MemoryEntry:
        """Convert to a MemoryEntry for storage."""
        content = f"Episode: {self.title}\n{self.description}"
        if self.outcome:
            content += f"\nOutcome: {self.outcome}"
        
        return MemoryEntry(
            memory_id=self.episode_id,
            memory_type=MemoryType.EPISODIC,
            content=content,
            metadata={
                "title": self.title,
                "context": self.context,
                "participants": self.participants,
                "outcome": self.outcome,
                "related_episodes": self.related_episodes,
            },
            tags=self.tags,
            importance=self.importance,
            created_at=self.created_at,
        )
    
    @classmethod
    def from_memory_entry(cls, entry: MemoryEntry) -> Episode:
        """Create Episode from MemoryEntry."""
        return cls(
            episode_id=entry.memory_id,
            title=entry.metadata.get("title", ""),
            description=entry.content.replace("Episode: ", "").split("\nOutcome:")[0],
            context=entry.metadata.get("context", {}),
            participants=entry.metadata.get("participants", []),
            outcome=entry.metadata.get("outcome"),
            tags=entry.tags,
            importance=entry.importance,
            created_at=entry.created_at,
            related_episodes=entry.metadata.get("related_episodes", []),
        )


class EpisodicMemory:
    """Manages episodic memories - events with temporal and contextual richness."""
    
    def __init__(self, store):
        self.store = store
        self._episode_index: dict[str, Episode] = {}
    
    async def add_episode(
        self,
        title: str,
        description: str,
        context: dict[str, Any],
        participants: Optional[list[str]] = None,
        outcome: Optional[str] = None,
        tags: Optional[list[str]] = None,
        importance: float = 1.0,
        related_episodes: Optional[list[str]] = None,
    ) -> Episode:
        """Add a new episode."""
        episode = Episode(
            episode_id=str(uuid.uuid4()),
            title=title,
            description=description,
            context=context,
            participants=participants or [],
            outcome=outcome,
            tags=tags or [],
            importance=importance,
            related_episodes=related_episodes or [],
        )
        
        entry = episode.to_memory_entry()
        await self.store.add(entry)
        self._episode_index[episode.episode_id] = episode
        
        trace_event("episode_added", episode_id=episode.episode_id, title=title)
        return episode
    
    async def get_episode(self, episode_id: str) -> Optional[Episode]:
        """Get an episode by ID."""
        if episode_id in self._episode_index:
            return self._episode_index[episode_id]
        
        entry = await self.store.get(episode_id)
        if entry and entry.memory_type == MemoryType.EPISODIC:
            episode = Episode.from_memory_entry(entry)
            self._episode_index[episode_id] = episode
            return episode
        return None
    
    async def search_episodes(
        self,
        query: str,
        limit: int = 10,
        participant: Optional[str] = None,
        since: Optional[datetime] = None,
        until: Optional[datetime] = None,
    ) -> list[Episode]:
        """Search episodes."""
        entries = await self.store.search(query, MemoryType.EPISODIC, limit * 2)
        
        episodes = []
        for entry in entries:
            episode = Episode.from_memory_entry(entry)
            
            # Apply filters
            if participant and participant not in episode.participants:
                continue
            if since and episode.created_at < since:
                continue
            if until and episode.created_at > until:
                continue
            
            episodes.append(episode)
            if len(episodes) >= limit:
                break
        
        return episodes
    
    async def get_recent_episodes(
        self,
        limit: int = 10,
        participant: Optional[str] = None,
    ) -> list[Episode]:
        """Get most recent episodes."""
        # Search with empty query to get all, then sort by time
        entries = await self.store.search("", MemoryType.EPISODIC, limit * 3)
        
        episodes = []
        for entry in entries:
            episode = Episode.from_memory_entry(entry)
            if participant and participant not in episode.participants:
                continue
            episodes.append(episode)
        
        episodes.sort(key=lambda e: e.created_at, reverse=True)
        return episodes[:limit]
    
    async def link_episodes(self, episode_id1: str, episode_id2: str) -> bool:
        """Link two episodes as related."""
        ep1 = await self.get_episode(episode_id1)
        ep2 = await self.get_episode(episode_id2)
        
        if not ep1 or not ep2:
            return False
        
        if episode_id2 not in ep1.related_episodes:
            ep1.related_episodes.append(episode_id2)
            await self.store.add(ep1.to_memory_entry())
        
        if episode_id1 not in ep2.related_episodes:
            ep2.related_episodes.append(episode_id1)
            await self.store.add(ep2.to_memory_entry())
        
        return True
    
    async def get_related_episodes(self, episode_id: str) -> list[Episode]:
        """Get episodes related to the given episode."""
        episode = await self.get_episode(episode_id)
        if not episode:
            return []
        
        related = []
        for rel_id in episode.related_episodes:
            rel = await self.get_episode(rel_id)
            if rel:
                related.append(rel)
        return related