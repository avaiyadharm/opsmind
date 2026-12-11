"""RAG retrieval pipeline: dense (Qdrant) + sparse (BM25) -> RRF -> optional rerank.

The relational DB is the source of truth for chunk text (citations, BM25); Qdrant
stores vectors. ``InMemoryChunkStore`` is used by tests/evaluation and as the
backend's per-organisation cache of chunk text.
"""

from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass, field
from typing import Literal

from rag_engine.embeddings.embedders import Embedder
from rag_engine.retrieval.bm25 import BM25Index
from rag_engine.retrieval.fusion import reciprocal_rank_fusion
from rag_engine.retrieval.vector_store import QdrantVectorStore

log = logging.getLogger("opsmind.rag")
Mode = Literal["sparse", "dense", "hybrid", "hybrid_rerank", "adaptive"]


@dataclass
class ChunkRecord:
    id: str
    document_id: str
    organization_id: str
    title: str
    heading: str
    text: str
    document_type: str = "documentation"
    page: int | None = None
    ordinal: int = 0


@dataclass
class RetrievedChunk:
    chunk: ChunkRecord
    score: float
    ranks: dict[str, int] = field(default_factory=dict)

    def citation(self) -> str:
        heading = self.chunk.heading
        if heading.startswith(self.chunk.title):
            heading = heading[len(self.chunk.title):].lstrip(" >")
        loc = f" — {heading}" if heading else ""
        page = f" (p. {self.chunk.page})" if self.chunk.page else ""
        return f"{self.chunk.title}{loc}{page}"


class InMemoryChunkStore:
    """org -> chunk_id -> ChunkRecord, with a lazily rebuilt BM25 index per org."""

    def __init__(self) -> None:
        self._chunks: dict[str, dict[str, ChunkRecord]] = {}
        self._bm25: dict[str, BM25Index] = {}
        self._lock = threading.Lock()

    def add(self, chunks: list[ChunkRecord]) -> None:
        with self._lock:
            for c in chunks:
                self._chunks.setdefault(c.organization_id, {})[c.id] = c
                self._bm25.pop(c.organization_id, None)  # invalidate

    def remove_document(self, organization_id: str, document_id: str) -> None:
        with self._lock:
            org = self._chunks.get(organization_id, {})
            for cid in [k for k, v in org.items() if v.document_id == document_id]:
                del org[cid]
            self._bm25.pop(organization_id, None)

    def get(self, organization_id: str, chunk_id: str) -> ChunkRecord | None:
        return self._chunks.get(organization_id, {}).get(chunk_id)

    def all(self, organization_id: str) -> list[ChunkRecord]:
        with self._lock:
            return list(self._chunks.get(organization_id, {}).values())

    def bm25(self, organization_id: str) -> BM25Index:
        with self._lock:
            idx = self._bm25.get(organization_id)
            if idx is None:
                idx = BM25Index().build([(c.id, f"{c.title}\n{c.heading}\n{c.text}")
                                         for c in self._chunks.get(organization_id, {}).values()])
                self._bm25[organization_id] = idx
            return idx


class RAGPipeline:
    def __init__(self, embedder: Embedder, store: QdrantVectorStore, chunks: InMemoryChunkStore | None = None,
                 reranker=None) -> None:
        self.embedder, self.store, self.reranker = embedder, store, reranker
        self.chunks = chunks or InMemoryChunkStore()


    # ---------------- indexing
    def index(self, records: list[ChunkRecord]) -> None:
        if not records:
            return
        vecs = self.embedder.embed([f"{r.title}\n{r.heading}\n{r.text}" for r in records])
        self.store.upsert([r.id for r in records], vecs, [
            {"organization_id": r.organization_id, "document_id": r.document_id, "title": r.title,
             "heading": r.heading, "page": r.page, "document_type": r.document_type} for r in records])
        self.chunks.add(records)

    def delete_document(self, organization_id: str, document_id: str) -> None:
        self.store.delete_document(document_id, organization_id)
        self.chunks.remove_document(organization_id, document_id)

    # ---------------- retrieval
    def search(self, organization_id: str, query: str, mode: Mode = "hybrid", top_k: int = 5,
               candidates: int = 20, document_types: list[str] | None = None) -> list[RetrievedChunk]:
        hits, _ = self.search_with_timings(organization_id, query, mode, top_k, candidates, document_types)
        return hits

    def search_with_timings(self, organization_id: str, query: str, mode: Mode = "hybrid", top_k: int = 5,
                            candidates: int = 20, document_types: list[str] | None = None
                            ) -> tuple[list[RetrievedChunk], dict[str, float]]:
        t0 = time.perf_counter()
        sparse: list[str] = []
        dense: list[str] = []
        if mode != "dense":
            allowed = ({c.id for c in self.chunks.all(organization_id) if c.document_type in document_types}
                       if document_types else None)
            sparse = [cid for cid, _ in self.chunks.bm25(organization_id).search(query, candidates, allowed)]
        t1 = time.perf_counter()
        if mode != "sparse":
            try:
                dense = [cid for cid, _ in self.store.search(self.embedder.embed_query(query), organization_id,
                                                             candidates, document_types)]
            except Exception as exc:  # vector DB down -> degrade to keyword retrieval
                log.warning("dense retrieval failed (%s); using BM25 only", exc)
                dense = []
        t2 = time.perf_counter()
        if mode == "sparse":
            fused = [(c, 1.0 / (i + 1)) for i, c in enumerate(sparse)]
        elif mode == "dense" or not sparse:
            fused = [(c, 1.0 / (i + 1)) for i, c in enumerate(dense)]
        else:
            fused = reciprocal_rank_fusion(dense, sparse)
        ranks = {"dense": {c: i + 1 for i, c in enumerate(dense)}, "sparse": {c: i + 1 for i, c in enumerate(sparse)}}
        results: list[RetrievedChunk] = []
        for cid, score in fused:
            rec = self.chunks.get(organization_id, cid)
            if rec is None or (document_types and rec.document_type not in document_types):
                continue
            results.append(RetrievedChunk(rec, score, {k: v[cid] for k, v in ranks.items() if cid in v}))
            if len(results) >= candidates:
                break
        # A shared leading chunk provides a cheap agreement signal. Divergent
        # rankings are the queries for which the optional cross-encoder can help.
        agree = bool(sparse and dense and sparse[0] == dense[0])
        reranked = self.reranker is not None and bool(results) and (mode == "hybrid_rerank" or (mode == "adaptive" and not agree))
        if reranked:
            order = self.reranker.rerank(query, [(r.chunk.id, r.chunk.text) for r in results], top_k)
            by_id = {r.chunk.id: r for r in results}
            results = [RetrievedChunk(by_id[c].chunk, s, by_id[c].ranks) for c, s in order]
        t3 = time.perf_counter()
        timings = {"sparse_ms": (t1 - t0) * 1e3, "dense_ms": (t2 - t1) * 1e3, "fuse_rerank_ms": (t3 - t2) * 1e3,
                             "total_ms": (t3 - t0) * 1e3}
        return results[:top_k], timings
