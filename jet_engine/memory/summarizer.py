"""Context Summarizer - Summarizes conversations and memories."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Optional

from .base import MemoryEntry, MemoryType, MemoryStore
from ..telemetry import trace_event, trace_span


@dataclass
class Summary:
    """A summary of conversation or memory."""
    
    summary_id: str
    source_type: str  # conversation, episodic, semantic, mixed
    source_ids: list[str]  # Memory IDs that were summarized
    content: str
    key_points: list[str] = field(default_factory=list)
    decisions: list[str] = field(default_factory=list)
    action_items: list[str] = field(default_factory=list)
    tokens_estimate: int = 0
    created_at: datetime = field(default_factory=datetime.utcnow)
    metadata: dict[str, Any] = field(default_factory=dict)
    
    def to_memory_entry(self) -> MemoryEntry:
        """Convert to a MemoryEntry."""
        content = f"Summary: {self.content}"
        if self.key_points:
            content += "\nKey Points:\n" + "\n".join(f"- {p}" for p in self.key_points)
        if self.decisions:
            content += "\nDecisions:\n" + "\n".join(f"- {d}" for d in self.decisions)
        if self.action_items:
            content += "\nAction Items:\n" + "\n".join(f"- {a}" for a in self.action_items)
        
        return MemoryEntry(
            memory_id=self.summary_id,
            memory_type=MemoryType.FACT,
            content=content,
            metadata={
                "source_type": self.source_type,
                "source_ids": self.source_ids,
                "key_points": self.key_points,
                "decisions": self.decisions,
                "action_items": self.action_items,
                "tokens_estimate": self.tokens_estimate,
            },
            tags=["summary", self.source_type],
            importance=0.8,
            created_at=self.created_at,
        )


class ContextSummarizer:
    """Summarizes conversations and memories using LLM."""
    
    def __init__(self, agent, store: MemoryStore):
        self.agent = agent
        self.store = store
    
    async def summarize_conversation(
        self,
        session_id: str,
        max_messages: int = 50,
        focus: Optional[str] = None,
    ) -> Summary:
        """Summarize a conversation session."""
        # Get conversation messages from memory
        entries = await self.store.search(
            f"session:{session_id}",
            MemoryType.CONVERSATION,
            limit=max_messages,
        )
        
        if not entries:
            # Try searching without session filter
            entries = await self.store.search("", MemoryType.CONVERSATION, limit=max_messages)
        
        if not entries:
            return Summary(
                summary_id=f"sum_{session_id}",
                source_type="conversation",
                source_ids=[],
                content="No conversation found to summarize.",
            )
        
        # Build conversation text
        conversation_text = "\n".join(e.content for e in entries)
        source_ids = [e.memory_id for e in entries]
        
        return await self._summarize_text(
            conversation_text,
            source_type="conversation",
            source_ids=source_ids,
            focus=focus,
        )
    
    async def summarize_episodes(
        self,
        episode_ids: list[str],
        focus: Optional[str] = None,
    ) -> Summary:
        """Summarize a set of episodes."""
        from .episodic import EpisodicMemory
        
        episodic = EpisodicMemory(self.store)
        episodes = []
        for ep_id in episode_ids:
            ep = await episodic.get_episode(ep_id)
            if ep:
                episodes.append(ep)
        
        if not episodes:
            return Summary(
                summary_id=f"sum_episodes_{len(episode_ids)}",
                source_type="episodic",
                source_ids=episode_ids,
                content="No episodes found to summarize.",
            )
        
        text = "\n\n".join(
            f"Episode: {ep.title}\n{ep.description}\nOutcome: {ep.outcome or 'N/A'}"
            for ep in episodes
        )
        
        return await self._summarize_text(
            text,
            source_type="episodic",
            source_ids=episode_ids,
            focus=focus,
        )
    
    async def summarize_facts(
        self,
        subject: str,
        limit: int = 20,
    ) -> Summary:
        """Summarize all facts about a subject."""
        from .semantic import SemanticMemory
        
        semantic = SemanticMemory(self.store, self.agent)
        facts = await semantic.get_facts_about(subject, limit=limit)
        
        if not facts:
            return Summary(
                summary_id=f"sum_facts_{subject}",
                source_type="semantic",
                source_ids=[],
                content=f"No facts found about {subject}.",
            )
        
        text = "\n".join(f.to_natural_language() for f in facts)
        source_ids = [f.fact_id for f in facts]
        
        return await self._summarize_text(
            text,
            source_type="semantic",
            source_ids=source_ids,
            focus=f"Facts about {subject}",
        )
    
    async def _summarize_text(
        self,
        text: str,
        source_type: str,
        source_ids: list[str],
        focus: Optional[str] = None,
    ) -> Summary:
        """Use LLM to summarize text."""
        
        focus_prompt = f"\nFocus on: {focus}" if focus else ""
        
        prompt = f"""Summarize the following {source_type} content concisely.

{focus_prompt}

Content:
{text}

Return a JSON object with:
- content: A concise summary (2-3 paragraphs max)
- key_points: Array of key points (3-5 items)
- decisions: Array of decisions made (if any)
- action_items: Array of action items (if any)

Example:
{{
  "content": "The team discussed market trends and decided to...",
  "key_points": ["Market trending up", "Volatility increasing"],
  "decisions": ["Increase position size", "Set tighter stops"],
  "action_items": ["Review portfolio tomorrow", "Update risk model"]
}}

Return ONLY the JSON object."""
        
        try:
            from ..providers import ChatCompletionRequest, ChatMessage
            
            request = ChatCompletionRequest(
                model=self.agent.config.default_model,
                messages=[
                    ChatMessage(role="system", content="You are a precise summarizer. Output only valid JSON."),
                    ChatMessage(role="user", content=prompt),
                ],
                temperature=0.3,
                max_tokens=1500,
            )
            
            completion = await self.agent.provider.chat_completion(request)
            
            if completion.choices:
                content = completion.choices[0].get("message", {}).get("content", "{}")
                summary_data = json.loads(content)
                
                summary = Summary(
                    summary_id=f"sum_{source_type}_{datetime.utcnow().timestamp()}",
                    source_type=source_type,
                    source_ids=source_ids,
                    content=summary_data.get("content", ""),
                    key_points=summary_data.get("key_points", []),
                    decisions=summary_data.get("decisions", []),
                    action_items=summary_data.get("action_items", []),
                    tokens_estimate=len(text) // 4,
                )
                
                # Store summary
                entry = summary.to_memory_entry()
                await self.store.add(entry)
                
                trace_event("summary_created", 
                           summary_id=summary.summary_id,
                           source_type=source_type,
                           tokens=summary.tokens_estimate)
                
                return summary
        
        except Exception as e:
            trace_event("summarization_error", error=str(e))
        
        # Fallback summary
        return Summary(
            summary_id=f"sum_{source_type}_fallback",
            source_type=source_type,
            source_ids=source_ids,
            content=text[:500] + "..." if len(text) > 500 else text,
            tokens_estimate=len(text) // 4,
        )
    
    async def incremental_summarize(
        self,
        new_content: str,
        previous_summary: Summary,
        focus: Optional[str] = None,
    ) -> Summary:
        """Create an updated summary incorporating new content."""
        
        prompt = f"""Update the following summary with new information.

Previous Summary:
{previous_summary.content}

Key Points: {', '.join(previous_summary.key_points)}
Decisions: {', '.join(previous_summary.decisions)}
Action Items: {', '.join(previous_summary.action_items)}

New Content:
{new_content}

{f"Focus on: {focus}" if focus else ""}

Return updated JSON with same structure."""
        
        try:
            from ..providers import ChatCompletionRequest, ChatMessage
            
            request = ChatCompletionRequest(
                model=self.agent.config.default_model,
                messages=[
                    ChatMessage(role="system", content="You are a precise summarizer. Output only valid JSON."),
                    ChatMessage(role="user", content=prompt),
                ],
                temperature=0.3,
                max_tokens=1500,
            )
            
            completion = await self.agent.provider.chat_completion(request)
            
            if completion.choices:
                content = completion.choices[0].get("message", {}).get("content", "{}")
                summary_data = json.loads(content)
                
                # Merge with previous
                updated = Summary(
                    summary_id=f"sum_inc_{datetime.utcnow().timestamp()}",
                    source_type=previous_summary.source_type,
                    source_ids=previous_summary.source_ids,
                    content=summary_data.get("content", previous_summary.content),
                    key_points=summary_data.get("key_points", previous_summary.key_points),
                    decisions=summary_data.get("decisions", previous_summary.decisions),
                    action_items=summary_data.get("action_items", previous_summary.action_items),
                    tokens_estimate=previous_summary.tokens_estimate + len(new_content) // 4,
                    metadata={**previous_summary.metadata, "updated": True},
                )
                
                # Store updated summary
                entry = updated.to_memory_entry()
                await self.store.add(entry)
                
                return updated
        
        except Exception as e:
            trace_event("incremental_summarize_error", error=str(e))
        
        return previous_summary