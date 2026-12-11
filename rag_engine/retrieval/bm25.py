"""Okapi BM25 (sparse keyword retrieval), implemented directly.

score(D, Q) = Σ_q IDF(q) · f(q,D)·(k1+1) / (f(q,D) + k1·(1 − b + b·|D|/avgdl))
IDF(q) = ln(1 + (N − n(q) + 0.5)/(n(q) + 0.5))   (non-negative variant)

Index build O(total terms); query O(|Q| · postings) using an inverted index.
"""

from __future__ import annotations

import math
from collections import Counter, defaultdict

from rag_engine.tokenize import terms


class BM25Index:
    def __init__(self, k1: float = 1.5, b: float = 0.75) -> None:
        self.k1, self.b = k1, b
        self.ids: list[str] = []
        self.doc_len: list[int] = []
        self.postings: dict[str, list[tuple[int, int]]] = defaultdict(list)  # term -> [(doc_idx, tf)]
        self.avgdl = 0.0

    def build(self, docs: list[tuple[str, str]]) -> BM25Index:
        for idx, (doc_id, text) in enumerate(docs):
            tf = Counter(terms(text))
            self.ids.append(doc_id)
            self.doc_len.append(sum(tf.values()))
            for t, c in tf.items():
                self.postings[t].append((idx, c))
        self.avgdl = (sum(self.doc_len) / len(self.doc_len)) if self.doc_len else 0.0
        return self

    def idf(self, term: str) -> float:
        n = len(self.postings.get(term, ()))
        N = len(self.ids)
        return math.log(1 + (N - n + 0.5) / (n + 0.5))

    def search(self, query: str, top_k: int = 20, allowed: set[str] | None = None) -> list[tuple[str, float]]:
        if not self.ids:
            return []
        scores: dict[int, float] = defaultdict(float)
        for t in set(terms(query)):
            plist = self.postings.get(t)
            if not plist:
                continue
            idf = self.idf(t)
            for idx, tf in plist:
                if allowed is not None and self.ids[idx] not in allowed:
                    continue
                dl = self.doc_len[idx]
                denom = tf + self.k1 * (1 - self.b + self.b * dl / (self.avgdl or 1))
                scores[idx] += idf * tf * (self.k1 + 1) / denom
        ranked = sorted(scores.items(), key=lambda kv: kv[1], reverse=True)[:top_k]
        return [(self.ids[i], s) for i, s in ranked]

    def __len__(self) -> int:
        return len(self.ids)
