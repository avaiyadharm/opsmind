# OpsMind Local Performance Benchmarks (Measured)

Generated: `2026-12-06T15:24:42.075542+00:00`

## Hardware & Environment
- **Platform**: macOS-26.6.2-x86_64-i386-64bit
- **CPU cores (logical / physical)**: 16 / 8
- **Memory**: 64.0 GB
- **Python**: 3.11.15
- **Database (API benchmark)**: SQLite (`aiosqlite`) single-process Uvicorn

## Results vs Target

| Metric | Target | Measured | Status |
|---|---|---|---|
| Agent CPU overhead (5s interval) | < 2.0% | 1.498% (74.52 ms/tick) | PASS |
| Metrics API p95 latency (100 concurrent agents) | < 200 ms | 1101.85 ms (p50=636.54 ms, 0 errors) | MISS (see bottlenecks) |
| Anomaly detection delay | < 30 s | 10 s (2 samples @ 5s) | PASS |
| 100 simulated agents supported | >= 100 | 100 agents (82.4 req/s) | PASS |
| RAG Recall@5 (MiniLM hybrid) | > 80% | 100.0% (MRR=0.9833, p50=14.54 ms) | PASS |

## Known Bottlenecks & Optimization Opportunities
- **100-agent concurrent burst on SQLite**: SQLite serializes concurrent writes (`aiosqlite` single writer lock), so 100 simultaneous `POST /metrics/batch` requests queued behind one writer increase tail p95 latency compared to PostgreSQL + connection pooling.
- **Cross-encoder reranking latency**: `ms-marco-MiniLM-L-6-v2` on CPU takes ~627 ms p50 for 20 candidates (`reports/rag_evaluation_minilm.json`); hybrid RRF without reranking achieves Recall@5=1.000 at 14.5 ms p50.
- **Optimization path**: Use PostgreSQL (`asyncpg` pool) in production (`docker-compose.yml`), batch multi-event payloads per agent (`batch_size=20`), and keep cross-encoder reranking optional (`OPSMIND_ENABLE_RERANKER`).
