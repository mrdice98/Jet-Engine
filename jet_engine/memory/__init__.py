"""JET ENGINE memory management.

Provides conversation history, knowledge storage, and retrieval.
"""

from __future__ import annotations

from . import stores
from .base import (
    MemoryType,
    MemoryEntry,
    MemoryStore,
    InMemoryMemoryStore,
    MemoryManager,
)
from .episodic import Episode, EpisodicMemory
from .semantic import SemanticFact, SemanticMemory
from .namespaces import NamespaceConfig, NamespaceManager, NamespaceStats, NamespacedStore
from .summarizer import Summary, ContextSummarizer
from .retention import RetentionAction, RetentionRule, RetentionPolicy, RetentionManager, create_default_policies

from .stores.vector import (
    VectorDocument,
    EmbeddingProvider,
    VectorStoreBase,
    InMemoryVectorStore,
    ChromaVectorStore,
    QdrantVectorStore,
    VectorMemoryStore,
)

from .stores.hybrid import (
    HybridSearchResult,
    HybridStore,
    EmbeddingProviderAdapter,
    create_hybrid_store,
    create_agent_hybrid_store,
)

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