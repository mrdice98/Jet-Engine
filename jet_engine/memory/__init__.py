"""JET ENGINE memory management.

Provides conversation history, knowledge storage, and retrieval.
"""

from __future__ import annotations

from . import stores
from .base import (
    InMemoryMemoryStore,
    MemoryEntry,
    MemoryManager,
    MemoryStore,
    MemoryType,
)
from .episodic import Episode, EpisodicMemory
from .namespaces import NamespaceConfig, NamespacedStore, NamespaceManager, NamespaceStats
from .retention import (
    RetentionAction,
    RetentionManager,
    RetentionPolicy,
    RetentionRule,
    create_default_policies,
)
from .semantic import SemanticFact, SemanticMemory
from .stores.hybrid import (
    EmbeddingProviderAdapter,
    HybridSearchResult,
    HybridStore,
    create_agent_hybrid_store,
    create_hybrid_store,
)
from .stores.vector import (
    ChromaVectorStore,
    EmbeddingProvider,
    InMemoryVectorStore,
    QdrantVectorStore,
    VectorDocument,
    VectorMemoryStore,
    VectorStoreBase,
)
from .summarizer import ContextSummarizer, Summary

__all__ = [
    # Base
    "MemoryType",
    "MemoryEntry",
    "MemoryStore",
    "InMemoryMemoryStore",
    "MemoryManager",
    # Episodic
    "Episode",
    "EpisodicMemory",
    # Semantic
    "SemanticFact",
    "SemanticMemory",
    # Namespaces
    "NamespaceConfig",
    "NamespaceManager",
    "NamespaceStats",
    "NamespacedStore",
    # Summarizer
    "Summary",
    "ContextSummarizer",
    # Retention
    "RetentionAction",
    "RetentionRule",
    "RetentionPolicy",
    "RetentionManager",
    "create_default_policies",
    # Vector stores
    "VectorDocument",
    "EmbeddingProvider",
    "VectorStoreBase",
    "InMemoryVectorStore",
    "ChromaVectorStore",
    "QdrantVectorStore",
    "VectorMemoryStore",
    # Hybrid
    "HybridSearchResult",
    "HybridStore",
    "EmbeddingProviderAdapter",
    "create_hybrid_store",
    "create_agent_hybrid_store",
]
