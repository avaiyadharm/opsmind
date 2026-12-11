# Resume entry (ATS-friendly)

**OpsMind — AI-Powered Infrastructure Monitoring & Root Cause Analysis Platform** · Python, FastAPI, PostgreSQL,
Redis, Qdrant, PyTorch, scikit-learn, Next.js, TypeScript, Docker, GitHub Actions

- Built a Linux/macOS monitoring agent (`/proc`/`/sys` parsing, producer–consumer threads, SQLite offline buffering)
  and an async FastAPI pipeline with idempotent ingestion, sharded Redis task queues and WebSocket fan-out; sustained
  200 agents at 32 ms p95 ingestion latency with 0 errors, 100 % real-time delivery to 500 dashboard clients, and
  ~1.8× analysis throughput from horizontal worker sharding.
- Developed ML anomaly detection (Isolation Forest, One-Class SVM, PyTorch autoencoder) evaluated on labelled
  synthetic scenarios and real telemetry; per-host baselining cut real-data false alarms by 77 % (20.9 → 4.9 per
  hour), and a NumPy inference path verified identical to training cut scoring from 26 ms to 5 ms per sample.
- Designed hybrid RAG (BM25 + vector search, Reciprocal Rank Fusion; Recall@5 1.00 on a 30-query labelled set) and a
  bounded, evidence-verified agentic diagnosis workflow with 100 % citation validity, 0 prompt-injection leaks
  and automatic downgrading of fabricated LLM claims, shipped with a real-time Next.js dashboard and Docker Compose.

All figures come from benchmarks and evaluations run locally (docs/BENCHMARKS.md, docs/ML_EVALUATION.md,
docs/RAG_EVALUATION.md). ML/RAG figures use synthetic data, a self-authored query set and ~1 hour of real
telemetry from one machine; say so if asked. No LLM was evaluated end to end.

## V2 bullets

- Built a concurrent infrastructure-monitoring pipeline with FastAPI, PostgreSQL and Redis, using a transactional outbox, lease-based task ownership and versioned detector checkpoints.
- Improved timestamp-aware anomaly detection and evaluated Isolation Forest and robust Z-scores on held-out public NAB CPU telemetry alongside synthetic tests.
- Added evidence-checked AI responses and adaptive BM25/vector reranking to a Next.js dashboard with authenticated real-time WebSocket updates.

## V4 work

- Extended OpsMind’s PostgreSQL transactional outbox to incident diagnosis and knowledge indexing, and verified broker recovery, duplicate delivery and tenant-scoped replay.
- Optimized CPU and memory process ranking with bounded heaps, reducing ranking time by about 50% in a repeatable 4,000-row microbenchmark.
- Built reproducible anomaly and retrieval evaluation tooling and separated historical live LLM output from deterministic fallback performance.
