"""Composition root (dependency injection container).

Builds the long-lived collaborators once at startup and hands them to routes via
FastAPI dependencies. Tests construct their own container with fakes.
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass, field
from typing import Any

from app.core.config import Settings
from app.core.structures import LRUCache
from app.websocket.manager import ConnectionManager
from app.workers.queue import InMemoryTaskQueue, RedisTaskQueue, TaskQueue

log = logging.getLogger("opsmind.container")


@dataclass
class Container:
    settings: Settings
    queue: TaskQueue
    ws: ConnectionManager
    cache: LRUCache = field(default_factory=lambda: LRUCache(2048, ttl_seconds=30))
    redis: Any = None
    _detector: Any = None
    _rag: Any = None
    _rag_lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    knowledge_cache_lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    tracer_provider: Any = None
    provider: Any = None
    provider_error: str | None = None
    notifier: Any = None
    background: list[asyncio.Task] = field(default_factory=list)

    # --------------------------------------------------------- ML detector
    @property
    def detector(self):
        if self._detector is None:
            from ml_engine.online import OnlineAnomalyDetector

            self._detector = OnlineAnomalyDetector.from_registry(self.settings.model_dir, self.settings.active_detector,
                                                                 self.settings.anomaly_min_consecutive,
                                                                 self.settings.host_calibration_samples,
                                                                 trend=self.settings.trend_detection)
            log.info("anomaly detector loaded: %s", self._detector.model_label)
        return self._detector

    def reload_detector(self) -> str:
        self._detector = None
        return self.detector.model_label

    # --------------------------------------------------------- RAG (lazy: model load is slow)
    async def rag(self):
        if self._rag is None:
            async with self._rag_lock:
                if self._rag is None:
                    self._rag = await asyncio.to_thread(self._build_rag)
        return self._rag

    def _build_rag(self):
        from rag_engine.embeddings.embedders import create_embedder
        from rag_engine.pipeline import RAGPipeline
        from rag_engine.retrieval.vector_store import QdrantVectorStore

        s = self.settings
        embedder = create_embedder(s.embedding_backend, s.embedding_model)
        store = QdrantVectorStore(embedder.dim, embedder.name, url=s.qdrant_url, path=None if s.qdrant_url else s.qdrant_path)
        reranker = None
        if s.enable_reranker:
            try:
                from rag_engine.reranking.cross_encoder import CrossEncoderReranker

                reranker = CrossEncoderReranker(s.reranker_model)
            except Exception as exc:
                log.warning("reranker unavailable: %s", exc)
        log.info("RAG ready: embedder=%s collection=%s", embedder.name, store.collection)
        return RAGPipeline(embedder, store, reranker=reranker)


def build_container(settings: Settings) -> Container:
    queue: TaskQueue
    redis = None
    if settings.redis_url:
        import redis.asyncio as aioredis

        queue = RedisTaskQueue(settings.redis_url)
        redis = aioredis.from_url(settings.redis_url, decode_responses=True)
    else:
        queue = InMemoryTaskQueue()
    c = Container(settings=settings, queue=queue, ws=ConnectionManager(), redis=redis)
    try:
        from ai_engine.providers.factory import create_provider

        c.provider = create_provider(settings.llm_provider, settings.llm_model, settings.llm_base_url,
                                     settings.llm_api_key, settings.llm_timeout_seconds, settings.llm_num_threads)
    except ValueError as exc:  # misconfiguration -> degrade to deterministic rules, surfaced in /ready
        c.provider_error = str(exc)
        log.error("LLM provider disabled: %s", exc)
    return c
