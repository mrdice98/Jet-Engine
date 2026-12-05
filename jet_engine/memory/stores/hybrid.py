"""Hybrid Store - Combines keyword and vector search."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Optional

from ..base import MemoryEntry, MemoryType, MemoryStore
from .vector import VectorMemoryStore, VectorStoreBase, InMemoryVectorStore, EmbeddingProvider
from ...telemetry import trace_event


@dataclass
class HybridSearchResult:
    """Result from hybrid search."""
    entry: MemoryEntry
    keyword_score: float = 0.0
    vector_score: float = 0.0
    combined_score: float = 0.0


class HybridStore(MemoryStore):
    """Combines keyword-based and vector-based search."""
    
    def __init__(
        self,
        keyword_store: MemoryStore,
        vector_store: VectorMemoryStore,
        keyword_weight: float = 0.4,
        vector_weight: float = 0.6,
    ):
        self.keyword_store = keyword_store
        self.vector_store = vector_store
        self.keyword_weight = keyword_weight
        self.vector_weight = vector_weight
    
    async def add(self, entry: MemoryEntry) -> None:
        # Add to both stores
        await self.keyword_store.add(entry)
        await self.vector_store.add(entry)
    
    async def get(self, memory_id: str) -> Optional[MemoryEntry]:
        # Try keyword store first (exact match)
        entry = await self.keyword_store.get(memory_id)
        if entry:
            return entry
        # Fallback to vector store
        return await self.vector_store.get(memory_id)
    
    async def search(
        self,
        query: str,
        memory_type: Optional[MemoryType] = None,
        limit: int = 10,
    ) -> list[MemoryEntry]:
        # Get results from both stores
        keyword_results = await self.keyword_store.search(query, memory_type, limit * 2)
        vector_results = await self.vector_store.search(query, memory_type, limit * 2)
        
        # Combine and deduplicate
        combined = self._combine_results(keyword_results, vector_results)
        
        # Sort by combined score
        combined.sort(key=lambda r: r.combined_score, reverse=True)
        
        # Return top entries
        return [r.entry for r in combined[:limit]]
    
    async def delete(self, memory_id: str) -> bool:
        kw_deleted = await self.keyword_store.delete(memory_id)
        vec_deleted = await self.vector_store.delete(memory_id)
        return kw_deleted or vec_deleted
    
    async def clear(self, memory_type: Optional[MemoryType] = None) -> int:
        kw_count = await self.keyword_store.clear(memory_type)
        vec_count = await self.vector_store.clear(memory_type)
        return max(kw_count, vec_count)
    
    def _combine_results(
        self,
        keyword_results: list[MemoryEntry],
        vector_results: list[MemoryEntry],
    ) -> list[HybridSearchResult]:
        """Combine and score results from both stores."""
        # Build maps for quick lookup
        kw_map = {e.memory_id: (i, e) for i, e in enumerate(keyword_results)}
        vec_map = {e.memory_id: (i, e) for i, e in enumerate(vector_results)}
        
        all_ids = set(kw_map.keys()) | set(vec_map.keys())
        
        results = []
        for mem_id in all_ids:
            kw_idx, kw_entry = kw_map.get(mem_id, (None, None))
            vec_idx, vec_entry = vec_map.get(mem_id, (None, None))
            
            # Use the entry with more info (prefer vector for similarity score)
            entry = vec_entry or kw_entry
            
            # Calculate scores
            keyword_score = 0.0
            if kw_idx is not None:
                # Normalize by position (0 = best)
                keyword_score = 1.0 - (kw_idx / max(len(keyword_results), 1))
            
            vector_score = 0.0
            if vec_idx is not None:
                # Use similarity score from vector search if available
                vector_score = vec_entry.metadata.get("similarity_score", 0.0)
                if vector_score == 0.0:
                    vector_score = 1.0 - (vec_idx / max(len(vector_results), 1))
            
            combined = (
                self.keyword_weight * keyword_score +
                self.vector_weight * vector_score
            )
            
            results.append(HybridSearchResult(
                entry=entry,
                keyword_score=keyword_score,
                vector_score=vector_score,
                combined_score=combined,
            ))
        
        return results


def create_hybrid_store(
    base_store: MemoryStore,
    embedding_provider: EmbeddingProvider,
    keyword_weight: float = 0.4,
    vector_weight: float = 0.6,
) -> HybridStore:
    """Factory to create a hybrid store with in-memory vector backend."""
    vector_backend = InMemoryVectorStore()
    vector_store = VectorMemoryStore(vector_backend, embedding_provider, base_store)
    return HybridStore(base_store, vector_store, keyword_weight, vector_weight)


class EmbeddingProviderAdapter(EmbeddingProvider):
    """Adapter to use JET ENGINE agent's provider for embeddings."""
    
    def __init__(self, agent, model: str = "text-embedding-3-small"):
        self.agent = agent
        self.model = model
        self._dimension = 1536  # Default for text-embedding-3-small
    
    @property
    def dimension(self) -> int:
        return self._dimension
    
    @property
    def model_name(self) -> str:
        return self.model
    
    async def embed(self, text: str) -> list[float]:
        # Use agent's provider if it supports embeddings
        # For now, return a deterministic hash-based embedding
        # In production, this would call the provider's embedding endpoint
        import hashlib
        
        # Simple deterministic embedding for testing
        hash_obj = hashlib.sha256(text.encode())
        hash_bytes = hash_obj.digest()
        
        # Convert to float array
        embedding = []
        for i in range(0, min(len(hash_bytes), self._dimension // 8), 8):
            chunk = hash_bytes[i:i+8]
            val = int.from_bytes(chunk, 'big') / (2**64)
            embedding.append(val * 2 - 1)  # Normalize to [-1, 1]
        
        # Pad or truncate
        if len(embedding) < self._dimension:
            embedding.extend([0.0] * (self._dimension - len(embedding)))
        else:
            embedding = embedding[:self._dimension]
        
        # Normalize
        norm = sum(x*x for x in embedding) ** 0.5
        if norm > 0:
            embedding = [x / norm for x in embedding]
        
        return embedding
    
    async def embed_batch(self, texts: list[str]) -> list[list[float]]:
        return [await self.embed(t) for t in texts]


async def create_agent_hybrid_store(
    agent,
    base_store: MemoryStore,
    keyword_weight: float = 0.4,
    vector_weight: float = 0.6,
) -> HybridStore:
    """Create hybrid store using agent's provider for embeddings."""
    embedding_provider = EmbeddingProviderAdapter(agent)
    return create_hybrid_store(base_store, embedding_provider, keyword_weight, vector_weight)