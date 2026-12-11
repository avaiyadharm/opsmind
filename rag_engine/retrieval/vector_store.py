"""Qdrant vector store wrapper. Uses a Qdrant server when ``url`` is set, otherwise the
embedded local mode (same API, persisted on disk) so development needs no extra service.
Every point carries ``organization_id`` and every search filters on it (tenant isolation).
"""

from __future__ import annotations

import logging
import threading
import uuid
from typing import Any

import numpy as np
from qdrant_client import QdrantClient
from qdrant_client.http import models as qm

log = logging.getLogger("opsmind.rag")


def point_id(chunk_id: str) -> str:
    # Qdrant ids must be UUIDs or ints; derive a stable UUID from our chunk id
    return str(uuid.uuid5(uuid.NAMESPACE_URL, f"opsmind:{chunk_id}"))


class QdrantVectorStore:
    def __init__(self, dim: int, model_name: str, url: str | None = None, path: str | None = None,
                 client: QdrantClient | None = None) -> None:
        if client is None:
            if url:
                client = QdrantClient(url=url, timeout=10)
            elif not path or path == ":memory:":
                client = QdrantClient(location=":memory:")
            else:
                client = QdrantClient(path=path)
        self.client = client
        safe = "".join(c if c.isalnum() else "_" for c in model_name)[-40:]
        self.collection = f"opsmind_chunks_{safe}_{dim}"
        self.dim = dim
        self._lock = threading.Lock()  # local mode is not safe for concurrent writers
        self.ensure_collection()

    def ensure_collection(self) -> None:
        with self._lock:
            if not self.client.collection_exists(self.collection):
                self.client.create_collection(self.collection, vectors_config=qm.VectorParams(size=self.dim, distance=qm.Distance.COSINE))
                for field in ("organization_id", "document_id"):
                    try:
                        self.client.create_payload_index(self.collection, field, qm.PayloadSchemaType.KEYWORD)
                    except Exception:  # local mode ignores payload indexes
                        pass

    def upsert(self, ids: list[str], vectors: np.ndarray, payloads: list[dict[str, Any]]) -> None:
        points = [qm.PointStruct(id=point_id(i), vector=v.tolist(), payload={**p, "chunk_id": i})
                  for i, v, p in zip(ids, vectors, payloads, strict=False)]
        with self._lock:
            for s in range(0, len(points), 128):
                self.client.upsert(self.collection, points=points[s:s + 128], wait=True)

    def search(self, vector: np.ndarray, organization_id: str, top_k: int = 20,
               document_types: list[str] | None = None) -> list[tuple[str, float]]:
        must: list[qm.Condition] = [qm.FieldCondition(key="organization_id", match=qm.MatchValue(value=organization_id))]
        if document_types:
            must.append(qm.FieldCondition(key="document_type", match=qm.MatchAny(any=document_types)))
        with self._lock:
            res = self.client.query_points(self.collection, query=vector.tolist(), limit=top_k,
                                           query_filter=qm.Filter(must=must), with_payload=["chunk_id"]).points
        return [(str(p.payload["chunk_id"]), float(p.score)) for p in res if p.payload]

    def delete_document(self, document_id: str, organization_id: str) -> None:
        with self._lock:
            self.client.delete(self.collection, points_selector=qm.FilterSelector(filter=qm.Filter(
                must=[qm.FieldCondition(key="document_id", match=qm.MatchValue(value=document_id)),
                      qm.FieldCondition(key="organization_id", match=qm.MatchValue(value=organization_id))])))

    def count(self, organization_id: str | None = None) -> int:
        flt = None
        if organization_id:
            flt = qm.Filter(must=[qm.FieldCondition(key="organization_id", match=qm.MatchValue(value=organization_id))])
        with self._lock:
            return self.client.count(self.collection, count_filter=flt, exact=True).count

    def healthy(self) -> bool:
        try:
            with self._lock:
                self.client.get_collections()
            return True
        except Exception:
            return False
