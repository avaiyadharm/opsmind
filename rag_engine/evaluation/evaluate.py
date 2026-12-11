"""Retrieval evaluation: keyword vs vector vs hybrid vs hybrid+rerank.

    python -m rag_engine.evaluation.evaluate [--embedding auto|hashing] [--rerank]

Relevance is judged at document level (a retrieved chunk is relevant if its source
document is in the labelled set). Metrics: Recall@K, Precision@K, MRR, NDCG@K, latency.
The labelled set (dataset.json) is small (30 queries) and was written by the project
author for the bundled knowledge base, so results indicate relative behaviour only.
"""

from __future__ import annotations

import argparse
import json
import math
import statistics
import time
from pathlib import Path

from rag_engine.chunking.chunker import chunk_pages
from rag_engine.embeddings.embedders import create_embedder
from rag_engine.loaders.loaders import load
from rag_engine.pipeline import ChunkRecord, Mode, RAGPipeline
from rag_engine.retrieval.vector_store import QdrantVectorStore

ORG = "eval-org"


def dedupe_docs(results) -> list[str]:
    seen, out = set(), []
    for r in results:
        if r.chunk.document_id not in seen:
            seen.add(r.chunk.document_id)
            out.append(r.chunk.document_id)
    return out


def metrics_at_k(ranked: list[str], relevant: set[str], k: int) -> dict[str, float]:
    top = ranked[:k]
    hits = [1 if d in relevant else 0 for d in top]
    recall = sum(hits) / len(relevant)
    precision = sum(hits) / k
    rr = next((1 / (i + 1) for i, h in enumerate(hits) if h), 0.0)
    dcg = sum(h / math.log2(i + 2) for i, h in enumerate(hits))
    idcg = sum(1 / math.log2(i + 2) for i in range(min(len(relevant), k)))
    return {"recall": recall, "precision": precision, "mrr": rr, "ndcg": dcg / idcg if idcg else 0.0}


def build_pipeline(kb: Path, embedding: str, rerank: bool, *, relative_ids: bool = False) -> RAGPipeline:
    embedder = create_embedder(embedding)
    store = QdrantVectorStore(embedder.dim, embedder.name, path=None)  # in-memory
    reranker = None
    if rerank:
        from rag_engine.reranking.cross_encoder import CrossEncoderReranker

        reranker = CrossEncoderReranker()
    pipe = RAGPipeline(embedder, store, reranker=reranker)
    records = []
    for f in sorted(kb.rglob("*.md")):
        doc = load(f.name, f.read_bytes())
        document_id = f.relative_to(kb).as_posix() if relative_ids else f.name
        for c in chunk_pages(doc.pages, 500, 75):
            records.append(ChunkRecord(f"{document_id}#{c.ordinal}", document_id, ORG, doc.title, c.heading, c.text,
                                       f.parent.name, c.page, c.ordinal))
    pipe.index(records)
    return pipe


def run(kb: str = "knowledge_base", embedding: str = "auto", rerank: bool = False, k: int = 5,
        report_dir: str = "reports", labels: str | None = None, candidates: int = 20) -> dict:
    if not 1 <= k <= candidates:
        raise ValueError("Require 1 <= k <= candidates")
    data = json.loads((Path(labels) if labels else Path(__file__).with_name("dataset.json")).read_text())
    pipe = build_pipeline(Path(kb), embedding, rerank, relative_ids=labels is not None)
    known = {chunk.document_id for chunk in pipe.chunks.all(ORG)}
    if not isinstance(data, list) or not data:
        raise ValueError("Expected a non-empty list of labelled queries")
    for item in data:
        if (not isinstance(item, dict) or not isinstance(item.get("q"), str) or not item["q"].strip()
                or not isinstance(item.get("relevant"), list) or not item["relevant"]
                or any(not isinstance(doc, str) or doc not in known for doc in item["relevant"])):
            raise ValueError("Every query requires text and a non-empty list of known relevant document IDs")
    modes: list[Mode] = ["sparse", "dense", "hybrid"]
    if rerank:
        modes.extend(["hybrid_rerank", "adaptive"])
    out: dict = {"embedding_model": pipe.embedder.name, "reranker": getattr(pipe.reranker, "name", None),
                 "queries": len(data), "k": k, "chunks_indexed": len(pipe.chunks.all(ORG)), "results": {}}
    for mode in modes:
        rows, lat = [], []
        for item in data:
            t0 = time.perf_counter()
            res = pipe.search(ORG, item["q"], mode=mode, top_k=candidates, candidates=candidates)
            lat.append((time.perf_counter() - t0) * 1e3)
            rows.append(metrics_at_k(dedupe_docs(res), set(item["relevant"]), k))
        agg = {m: round(statistics.mean(r[m] for r in rows), 4) for m in rows[0]}
        agg["hit_rate"] = round(statistics.mean(1.0 if r["recall"] > 0 else 0.0 for r in rows), 4)
        agg["latency_ms_p50"] = round(statistics.median(lat), 2)
        agg["latency_ms_p95"] = round(sorted(lat)[int(0.95 * (len(lat) - 1))], 2)
        out["results"][mode] = agg
        print(f"{mode:14s} Recall@{k}={agg['recall']:.3f} P@{k}={agg['precision']:.3f} MRR={agg['mrr']:.3f} "
              f"NDCG@{k}={agg['ndcg']:.3f} p50={agg['latency_ms_p50']}ms")
    Path(report_dir).mkdir(parents=True, exist_ok=True)
    name = f"rag_evaluation_{'hashing' if 'hashing' in pipe.embedder.name else 'minilm'}.json"
    Path(report_dir, name).write_text(json.dumps(out, indent=2))
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--kb", default="knowledge_base")
    ap.add_argument("--embedding", default="auto", choices=["auto", "hashing", "sentence-transformers"])
    ap.add_argument("--rerank", action="store_true")
    ap.add_argument("-k", type=int, default=5)
    ap.add_argument("--labels", help="JSON labels with corpus-relative paths")
    ap.add_argument("--report-dir", default="reports")
    ap.add_argument("--candidates", type=int, default=20)
    a = ap.parse_args()
    run(a.kb, a.embedding, a.rerank, a.k, a.report_dir, a.labels, a.candidates)
