"""Reciprocal Rank Fusion: RRF(d) = Σ_lists 1 / (k + rank_list(d)),  k = 60.

Rank-based, so it needs no score normalisation between BM25 (unbounded) and cosine
similarity ([-1, 1]). O(total list length).
"""

from __future__ import annotations

from collections import defaultdict


def reciprocal_rank_fusion(*ranked_lists: list[str], k: int = 60, weights: list[float] | None = None) -> list[tuple[str, float]]:
    weights = weights or [1.0] * len(ranked_lists)
    scores: dict[str, float] = defaultdict(float)
    for w, lst in zip(weights, ranked_lists, strict=False):
        for rank, doc_id in enumerate(lst, start=1):
            scores[doc_id] += w / (k + rank)
    return sorted(scores.items(), key=lambda kv: kv[1], reverse=True)
