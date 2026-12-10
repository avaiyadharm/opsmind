"""Optional cross-encoder reranker (ms-marco-MiniLM-L-6-v2, CPU).

A cross-encoder reads (query, passage) jointly, so it is more accurate than the
bi-encoder used for first-stage retrieval but O(candidates) forward passes -> we only
rerank the top fused candidates.
"""

from __future__ import annotations

import threading


class CrossEncoderReranker:
    def __init__(self, model_name: str = "cross-encoder/ms-marco-MiniLM-L-6-v2") -> None:
        from sentence_transformers import CrossEncoder

        self.model = CrossEncoder(model_name, device="cpu", max_length=512)
        self.name = model_name
        self._lock = threading.Lock()

    def rerank(self, query: str, items: list[tuple[str, str]], top_k: int) -> list[tuple[str, float]]:
        if not items:
            return []
        with self._lock:
            scores = self.model.predict([[query, text] for _, text in items], show_progress_bar=False)
        ranked = sorted(zip((i for i, _ in items), map(float, scores), strict=False), key=lambda kv: kv[1], reverse=True)
        return ranked[:top_k]
