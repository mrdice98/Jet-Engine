"""Vector Store - Embedding-based memory storage and retrieval."""

from __future__ import annotations

import asyncio
import uuid
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Optional

import numpy as np
from ..base import MemoryEntry, MemoryType, MemoryStore
from ...telemetry import trace_event


@dataclass
class VectorDocument:
    """A document with its embedding vector."""
    
    doc_id: str
    content: str
    embedding: list[float]
    metadata: dict[str, Any] = field(default_factory=dict)
    memory_type: MemoryType = MemoryType.FACT
    created_at: datetime = field(default_factory=datetime.utcnow)


class EmbeddingProvider(ABC):
    """Abstract embedding provider."""
    
    @abstractmethod
    async def embed(self, text: str) -> list[float]:
        """Generate embedding for text."""
        pass
    
    @abstractmethod
    async def embed_batch(self, texts: list[str]) -> list[list[float]]:
        """Generate embeddings for multiple texts."""
        pass
    
    @property
    @abstractmethod
    def dimension(self) -> int:
        """Embedding dimension."""
        pass
    
    @property
    @abstractmethod
    def model_name(self) -> str:
        """Model name."""
        pass


class VectorStoreBase(ABC):
    """Abstract vector store."""
    
    @abstractmethod
    async def add(self, doc: VectorDocument) -> None:
        """Add a document."""
        pass
    
    @abstractmethod
    async def add_batch(self, docs: list[VectorDocument]) -> None:
        """Add multiple documents."""
        pass
    
    @abstractmethod
    async def search(
        self,
        query_embedding: list[float],
        limit: int = 10,
        filter_metadata: Optional[dict[str, Any]] = None,
    ) -> list[tuple[VectorDocument, float]]:
        """Search for similar documents. Returns (doc, score) tuples."""
        pass
    
    @abstractmethod
    async def delete(self, doc_id: str) -> bool:
        """Delete a document."""
        pass
    
    @abstractmethod
    async def clear(self) -> int:
        """Clear all documents."""
        pass
    
    @abstractmethod
    async def get(self, doc_id: str) -> Optional[VectorDocument]:
        """Get a document by ID."""
        pass


class InMemoryVectorStore(VectorStoreBase):
    """In-memory vector store using numpy for similarity search."""
    
    def __init__(self):
        self._documents: dict[str, VectorDocument] = {}
        self._embeddings: dict[str, np.ndarray] = {}
    
    async def add(self, doc: VectorDocument) -> None:
        self._documents[doc.doc_id] = doc
        self._embeddings[doc.doc_id] = np.array(doc.embedding, dtype=np.float32)
    
    async def add_batch(self, docs: list[VectorDocument]) -> None:
        for doc in docs:
            await self.add(doc)
    
    async def search(
        self,
        query_embedding: list[float],
        limit: int = 10,
        filter_metadata: Optional[dict[str, Any]] = None,
    ) -> list[tuple[VectorDocument, float]]:
        if not self._embeddings:
            return []
        
        query_vec = np.array(query_embedding, dtype=np.float32)
        
        # Normalize query
        query_norm = np.linalg.norm(query_vec)
        if query_norm > 0:
            query_vec = query_vec / query_norm
        
        results = []
        for doc_id, embedding in self._embeddings.items():
            doc = self._documents[doc_id]
            
            # Apply metadata filter
            if filter_metadata:
                match = True
                for k, v in filter_metadata.items():
                    if doc.metadata.get(k) != v:
                        match = False
                        break
                if not match:
                    continue
            
            # Cosine similarity
            doc_norm = np.linalg.norm(embedding)
            if doc_norm > 0:
                similarity = np.dot(query_vec, embedding / doc_norm)
            else:
                similarity = 0.0
            
            results.append((doc, float(similarity)))
        
        # Sort by similarity (descending)
        results.sort(key=lambda x: x[1], reverse=True)
        return results[:limit]
    
    async def delete(self, doc_id: str) -> bool:
        if doc_id in self._documents:
            del self._documents[doc_id]
            del self._embeddings[doc_id]
            return True
        return False
    
    async def clear(self) -> int:
        count = len(self._documents)
        self._documents.clear()
        self._embeddings.clear()
        return count
    
    async def get(self, doc_id: str) -> Optional[VectorDocument]:
        return self._documents.get(doc_id)


class VectorMemoryStore(MemoryStore):
    """Memory store backed by vector database for semantic search."""
    
    def __init__(
        self,
        vector_store: VectorStoreBase,
        embedding_provider: EmbeddingProvider,
        base_store: Optional[MemoryStore] = None,
    ):
        self.vector_store = vector_store
        self.embedding_provider = embedding_provider
        self.base_store = base_store  # For exact lookups and metadata
    
    async def add(self, entry: MemoryEntry) -> None:
        # Generate embedding
        embedding = await self.embedding_provider.embed(entry.content)
        
        doc = VectorDocument(
            doc_id=entry.memory_id,
            content=entry.content,
            embedding=embedding,
            metadata={
                "memory_type": entry.memory_type.value,
                "tags": entry.tags,
                "importance": entry.importance,
                **entry.metadata,
            },
            memory_type=entry.memory_type,
            created_at=entry.created_at,
        )
        
        await self.vector_store.add(doc)
        
        # Also store in base store if available
        if self.base_store:
            await self.base_store.add(entry)
    
    async def get(self, memory_id: str) -> Optional[MemoryEntry]:
        if self.base_store:
            return await self.base_store.get(memory_id)
        
        # Try vector store
        doc = await self.vector_store.get(memory_id)
        if doc:
            return self._doc_to_entry(doc)
        return None
    
    async def search(
        self,
        query: str,
        memory_type: Optional[MemoryType] = None,
        limit: int = 10,
    ) -> list[MemoryEntry]:
        # Generate query embedding
        query_embedding = await self.embedding_provider.embed(query)
        
        # Build filter
        filter_metadata = {}
        if memory_type:
            filter_metadata["memory_type"] = memory_type.value
        
        # Search vector store
        results = await self.vector_store.search(
            query_embedding,
            limit=limit,
            filter_metadata=filter_metadata,
        )
        
        # Convert to MemoryEntries
        entries = []
        for doc, score in results:
            entry = self._doc_to_entry(doc)
            entry.metadata["similarity_score"] = score
            entries.append(entry)
        
        return entries
    
    async def delete(self, memory_id: str) -> bool:
        deleted = await self.vector_store.delete(memory_id)
        if self.base_store:
            await self.base_store.delete(memory_id)
        return deleted
    
    async def clear(self, memory_type: Optional[MemoryType] = None) -> int:
        if memory_type:
            # Delete by filter - would need store-specific implementation
            # For now, clear all
            pass
        count = await self.vector_store.clear()
        if self.base_store:
            await self.base_store.clear(memory_type)
        return count
    
    def _doc_to_entry(self, doc: VectorDocument) -> MemoryEntry:
        """Convert VectorDocument to MemoryEntry."""
        return MemoryEntry(
            memory_id=doc.doc_id,
            memory_type=doc.memory_type,
            content=doc.content,
            metadata={k: v for k, v in doc.metadata.items() 
                     if k not in ["memory_type", "tags", "importance"]},
            tags=doc.metadata.get("tags", []),
            importance=doc.metadata.get("importance", 1.0),
            created_at=doc.created_at,
        )


# Optional: ChromaDB backend
class ChromaVectorStore(VectorStoreBase):
    """ChromaDB vector store backend."""
    
    def __init__(self, collection_name: str = "jet_engine_memory", persist_dir: str = "./chroma_db"):
        self.collection_name = collection_name
        self.persist_dir = persist_dir
        self._client = None
        self._collection = None
    
    async def _ensure_client(self) -> None:
        if self._client is None:
            try:
                import chromadb
                from chromadb.config import Settings
                
                self._client = chromadb.PersistentClient(
                    path=self.persist_dir,
                    settings=Settings(anonymized_telemetry=False),
                )
                self._collection = self._client.get_or_create_collection(
                    name=self.collection_name,
                    metadata={"hnsw:space": "cosine"},
                )
            except ImportError:
                raise RuntimeError("chromadb not installed. Install with: pip install chromadb")
    
    async def add(self, doc: VectorDocument) -> None:
        await self._ensure_client()
        self._collection.add(
            ids=[doc.doc_id],
            embeddings=[doc.embedding],
            documents=[doc.content],
            metadatas=[doc.metadata],
        )
    
    async def add_batch(self, docs: list[VectorDocument]) -> None:
        await self._ensure_client()
        self._collection.add(
            ids=[d.doc_id for d in docs],
            embeddings=[d.embedding for d in docs],
            documents=[d.content for d in docs],
            metadatas=[d.metadata for d in docs],
        )
    
    async def search(
        self,
        query_embedding: list[float],
        limit: int = 10,
        filter_metadata: Optional[dict[str, Any]] = None,
    ) -> list[tuple[VectorDocument, float]]:
        await self._ensure_client()
        
        where = filter_metadata if filter_metadata else None
        
        results = self._collection.query(
            query_embeddings=[query_embedding],
            n_results=limit,
            where=where,
            include=["documents", "metadatas", "distances"],
        )
        
        out = []
        if results["ids"] and results["ids"][0]:
            for i, doc_id in enumerate(results["ids"][0]):
                doc = VectorDocument(
                    doc_id=doc_id,
                    content=results["documents"][0][i],
                    embedding=[],  # Not returned by default
                    metadata=results["metadatas"][0][i] or {},
                    memory_type=MemoryType(results["metadatas"][0][i].get("memory_type", "fact")),
                )
                # ChromaDB returns distances, convert to similarity
                distance = results["distances"][0][i]
                similarity = 1.0 - distance
                out.append((doc, similarity))
        
        return out
    
    async def delete(self, doc_id: str) -> bool:
        await self._ensure_client()
        try:
            self._collection.delete(ids=[doc_id])
            return True
        except Exception:
            return False
    
    async def clear(self) -> int:
        await self._ensure_client()
        # Get all IDs and delete
        all_docs = self._collection.get()
        if all_docs["ids"]:
            self._collection.delete(ids=all_docs["ids"])
            return len(all_docs["ids"])
        return 0
    
    async def get(self, doc_id: str) -> Optional[VectorDocument]:
        await self._ensure_client()
        results = self._collection.get(ids=[doc_id], include=["documents", "metadatas", "embeddings"])
        if results["ids"] and results["ids"][0]:
            return VectorDocument(
                doc_id=doc_id,
                content=results["documents"][0][0],
                embedding=results["embeddings"][0][0] if results["embeddings"] else [],
                metadata=results["metadatas"][0][0] or {},
            )
        return None


# Optional: Qdrant backend
class QdrantVectorStore(VectorStoreBase):
    """Qdrant vector store backend."""
    
    def __init__(self, collection_name: str = "jet_engine_memory", url: str = "http://localhost:6333"):
        self.collection_name = collection_name
        self.url = url
        self._client = None
    
    async def _ensure_client(self) -> None:
        if self._client is None:
            try:
                from qdrant_client import QdrantClient
                from qdrant_client.models import Distance, VectorParams
                
                self._client = QdrantClient(url=self.url)
                
                # Create collection if not exists
                collections = self._client.get_collections().collections
                if not any(c.name == self.collection_name for c in collections):
                    self._client.create_collection(
                        collection_name=self.collection_name,
                        vectors_config=VectorParams(size=1536, distance=Distance.COSINE),
                    )
            except ImportError:
                raise RuntimeError("qdrant-client not installed. Install with: pip install qdrant-client")
    
    async def add(self, doc: VectorDocument) -> None:
        await self._ensure_client()
        from qdrant_client.models import PointStruct
        
        self._client.upsert(
            collection_name=self.collection_name,
            points=[PointStruct(
                id=doc.doc_id,
                vector=doc.embedding,
                payload={
                    "content": doc.content,
                    **doc.metadata,
                },
            )],
        )
    
    async def add_batch(self, docs: list[VectorDocument]) -> None:
        await self._ensure_client()
        from qdrant_client.models import PointStruct
        
        points = [
            PointStruct(
                id=doc.doc_id,
                vector=doc.embedding,
                payload={
                    "content": doc.content,
                    **doc.metadata,
                },
            )
            for doc in docs
        ]
        self._client.upsert(collection_name=self.collection_name, points=points)
    
    async def search(
        self,
        query_embedding: list[float],
        limit: int = 10,
        filter_metadata: Optional[dict[str, Any]] = None,
    ) -> list[tuple[VectorDocument, float]]:
        await self._ensure_client()
        from qdrant_client.models import Filter, FieldCondition, MatchValue
        
        query_filter = None
        if filter_metadata:
            conditions = [
                FieldCondition(key=k, match=MatchValue(value=v))
                for k, v in filter_metadata.items()
            ]
            query_filter = Filter(must=conditions)
        
        results = self._client.search(
            collection_name=self.collection_name,
            query_vector=query_embedding,
            limit=limit,
            query_filter=query_filter,
            with_payload=True,
            with_vectors=False,
        )
        
        out = []
        for hit in results:
            payload = hit.payload or {}
            content = payload.pop("content", "")
            doc = VectorDocument(
                doc_id=str(hit.id),
                content=content,
                embedding=[],
                metadata=payload,
            )
            out.append((doc, hit.score))
        
        return out
    
    async def delete(self, doc_id: str) -> bool:
        await self._ensure_client()
        try:
            self._client.delete(collection_name=self.collection_name, points_selector=[doc_id])
            return True
        except Exception:
            return False
    
    async def clear(self) -> int:
        await self._ensure_client()
        # Delete collection and recreate
        self._client.delete_collection(self.collection_name)
        from qdrant_client.models import Distance, VectorParams
        self._client.create_collection(
            collection_name=self.collection_name,
            vectors_config=VectorParams(size=1536, distance=Distance.COSINE),
        )
        return 0
    
    async def get(self, doc_id: str) -> Optional[VectorDocument]:
        await self._ensure_client()
        results = self._client.retrieve(
            collection_name=self.collection_name,
            ids=[doc_id],
            with_payload=True,
            with_vectors=True,
        )
        if results:
            hit = results[0]
            payload = hit.payload or {}
            content = payload.pop("content", "")
            return VectorDocument(
                doc_id=str(hit.id),
                content=content,
                embedding=hit.vector or [],
                metadata=payload,
            )
        return None