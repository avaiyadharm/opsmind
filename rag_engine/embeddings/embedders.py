"""Embedding backends (Adapter + Factory).

* ``SentenceTransformerEmbedder`` — default: all-MiniLM-L6-v2 (384-d, ~90 MB, CPU).
* ``HashingEmbedder`` — documented *development adapter* for fully offline use / CI:
  signed feature hashing of unigrams+bigrams into 384 dims, L2-normalised. It is a
  lexical (not semantic) embedding; retrieval-eval numbers state which backend ran.
"""

from __future__ import annotations

import abc
import hashlib
import logging
import threading

import numpy as np

from rag_engine.tokenize import terms

log = logging.getLogger("opsmind.rag")


class Embedder(abc.ABC):
    name: str
    dim: int

    @abc.abstractmethod
    def embed(self, texts: list[str]) -> np.ndarray:
        """Return float32 array (n, dim), L2-normalised (cosine == dot)."""

    def embed_query(self, text: str) -> np.ndarray:
        return self.embed([text])[0]


class HashingEmbedder(Embedder):
    def __init__(self, dim: int = 384) -> None:
        self.dim = dim
        self.name = f"hashing-{dim}"

    def _vec(self, text: str) -> np.ndarray:
        v = np.zeros(self.dim, dtype=np.float32)
        toks = terms(text)
        feats = toks + [f"{a} {b}" for a, b in zip(toks, toks[1:], strict=False)]
        for f in feats:
            h = int.from_bytes(hashlib.blake2b(f.encode(), digest_size=8).digest(), "little")
            v[h % self.dim] += 1.0 if (h >> 32) & 1 else -1.0
        n = np.linalg.norm(v)
        return v / n if n else v

    def embed(self, texts: list[str]) -> np.ndarray:
        return np.stack([self._vec(t) for t in texts]) if texts else np.zeros((0, self.dim), np.float32)


class SentenceTransformerEmbedder(Embedder):
    def __init__(self, model_name: str) -> None:
        from sentence_transformers import SentenceTransformer

        self.model = SentenceTransformer(model_name, device="cpu")
        dim = self.model.get_sentence_embedding_dimension()
        if dim is None:
            raise ValueError(f"model {model_name} has no embedding dimension")
        self.dim = int(dim)
        self.name = model_name
        self._lock = threading.Lock()  # model forward pass is not re-entrant-safe across threads

    def embed(self, texts: list[str]) -> np.ndarray:
        with self._lock:
            arr = self.model.encode(texts, batch_size=32, normalize_embeddings=True, convert_to_numpy=True,
                                    show_progress_bar=False)
            return np.asarray(arr, dtype=np.float32)


def create_embedder(backend: str = "auto", model_name: str = "sentence-transformers/all-MiniLM-L6-v2") -> Embedder:
    if backend in ("auto", "sentence-transformers"):
        try:
            return SentenceTransformerEmbedder(model_name)
        except Exception as exc:
            if backend == "sentence-transformers":
                raise
            log.warning("sentence-transformers unavailable (%s); falling back to HashingEmbedder", exc)
    return HashingEmbedder()
