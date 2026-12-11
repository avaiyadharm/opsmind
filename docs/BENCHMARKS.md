# Benchmarks (measured)

Measured on 2026-12-06/07 on one machine. Development measurements, not production SLAs.

**Hardware**: MacBook Pro, Intel Core i9-9980HK (8 cores / 16 threads, 2.4 GHz), 64 GB RAM, macOS 26.
Docker Desktop VM: 16 vCPU, 7.75 GB. Python 3.11.15. Stack under test: Docker Compose — PostgreSQL 16, Redis 7.4,
Qdrant 1.12, API (2 uvicorn workers, 2-CPU limit), ML worker(s), AI worker, deterministic diagnoser (no LLM).

## Targets vs results

| Target (project brief) | Result | Status |
|---|---|---|
| Agent CPU overhead < ~2 % | 1.5–1.9 % of one core (0.12 % of 16 logical cores), 39 MiB RSS | ✅ |
| Metrics API p95 < 200 ms | 27.5 ms @ 100 agents, 32.5 ms @ 200 agents (simulator); 35 ms @ 100 users (Locust) | ✅ |
| ≥ 100 simulated agents | 200 agents, 7,199 events / 180 s, 0 errors | ✅ |
| Anomaly detection delay < 30 s | abrupt anomalies (CPU, network, disk, correlated) 5–10 s; slow memory leaks **58 s mean, 90 s worst** with the trend detector (was 110 s / 350 s) | ⚠️ met for abrupt anomalies, **not for slow leaks** |
| RAG Recall@5 > 80 % | 1.00 hybrid (MiniLM), 0.93 hybrid (offline hashing embedder); 30 self-authored queries | ✅ |
| > 80 % coverage of critical backend modules | 84 % total (135 tests); knowledge 97 %, analysis 96 %, ingestion 95 %, queue 93 %, incidents 90 %, diagnosis 90–96 %, auth 87 % | ✅ |

## 1. Agent overhead
`python -m agent.main`, defaults (5 s interval, all collectors, top-15 processes). CPU time from
`psutil.Process.cpu_times()` over 60 s: **1.92 %** of one core (backend unreachable) and 1.5 % (connected, from
`scripts/benchmark.py`); RSS 39 MiB. Dominant cost: enumerating ~845 macOS processes. Resilience observed with a
real agent on this Mac (653 samples): no lost samples across two backend restarts and a Docker Desktop crash
(events buffered in SQLite and delivered on reconnect). One 16 s gap occurred as the laptop went to sleep; its
cause was not determined. The 9.5 h sleep itself is a gap by design (the agent process was suspended).

## 2. Ingestion API under load
| Tool / deployment | Clients | Requests | Errors | p50 | p95 | max |
|---|---|---|---|---|---|---|
| simulate.py · Compose | 100 agents, 180 s | 3,600 | 0 | 18.2 ms | **27.5 ms** | 144 ms |
| simulate.py · Compose | 200 agents, 180 s | 7,199 | 0 | 18.4 ms | **32.5 ms** | 546 ms |
| Locust · Compose | 100 users, 2 min | 2,365 batches | 0 | 17 ms | **35 ms** | 120 ms |
| simulate.py · dev stack (SQLite, in-process workers) | 100 agents | 1,600 | 0 | 900 ms | 2,498 ms | 4,388 ms |

The dev stack serialises every write on SQLite and runs ML in the API process: it is for laptops, not load.

## 3. Real-time fan-out (WebSocket) — `scripts/bench_system.py`
20 agents streaming for 30 s; every client subscribed to all metrics of the organisation.

| Clients | Deliveries expected | Received | Delivery | p50 | p95 | max |
|---|---|---|---|---|---|---|
| 100 | 44,000 | 44,000 | **100 %** | 31 ms | 85 ms | 132 ms |
| 500 | 140,000 | 140,000 | **100 %** | 76 ms | 161 ms | 324 ms |

Bug found by this benchmark: with 2 API processes only ~50 % of messages arrived, because each process broadcast
only the events it had ingested. API events now go through Redis pub/sub like worker events (regression test:
`tests/integration/test_ws_fanout_redis.py`).

## 4. Incident pipeline latency
Virtual agent with 80 samples of history, then a CPU spike, 3 runs:
incident created **66 ms** (median) after the confirming ingest; rule-based diagnosis available **37 ms** later
(retrieval + workflow in the AI worker). The 2-sample debounce adds one sampling interval (5 s) before that.

## 5. Read queries (50 requests each)
| Endpoint | p50 | p95 |
|---|---|---|
| dashboard summary (1 h) | 9 ms | 10 ms |
| metrics history 1 h / 24 h | 15 / 14 ms | 16 / 19 ms |
| incidents list | 14 ms | 17 ms |
| servers list | 17 ms | 21 ms |
| log search (`ILIKE`) | 49 ms | 54 ms |

Log search was the slowest: `ILIKE '%term%'` cannot use a B-tree. Migration 0003 adds `pg_trgm` GIN indexes on
`logs.message` and `logs.source`. Measured on 300,000 log rows in a throwaway PostgreSQL 16 (5 runs after a
warm-up, same SQL shape as the API):

| Query | Before | After | Plan after |
|---|---|---|---|
| count of matches | 299 ms | **17 ms** | BitmapOr of both trigram indexes |
| newest page (100 rows) | 287 ms | **9.4 ms** | same |

Cost: the message index is 61 MB for 300k rows, and every log insert maintains it.

## 6. Worker throughput and horizontal scaling
Burst: 50 servers × 200 events (10,000 events, 200 analysis tasks) as fast as possible.
| ML workers (shards) | Ingest | Analysis drained | Runs |
|---|---|---|---|
| 1 | 1,250–1,330 events/s | **79–103 events/s** | 3 |
| 2 | 1,170–1,270 events/s | **148–189 events/s** | 2 |

≈1.8× with two shards. Ingestion is ~10× faster than one ML worker, so analysis capacity — not the API — is the
throughput ceiling; add shards (`OPSMIND_ANALYSIS_SHARDS`, one worker per shard). One run hit a client-side
"server disconnected" error (keep-alive race at uvicorn's 5 s default); the server keep-alive is now 30 s and the
retry-counting re-runs recorded 0 retries.

## 7. LLM diagnosis (Ollama, CPU)
qwen2.5:1.5b in a 6-CPU container: 17.4 tokens/s with `num_thread=6` (1.7–3.5 tokens/s with Ollama's default of
16 threads); median 63 s per incident diagnosis, 68 s per assistant answer, versus 0.02 s for the rule-based
diagnoser. Quality comparison: `docs/RAG_EVALUATION.md`.

## 8. ML / RAG
Online scoring (features + Isolation Forest) 5.0 ms p50 per sample, down from 26 ms after replacing per-call
pandas with a NumPy path verified identical to the training pipeline. Hybrid retrieval p50 14.5 ms (MiniLM, CPU);
cross-encoder reranking adds ~610 ms and is off by default. Details: `docs/ML_EVALUATION.md`,
`docs/RAG_EVALUATION.md`.

## Reproduce
```bash
docker compose up -d --build
docker compose exec -e OPSMIND_DEMO_CREDENTIALS_FILE=/app/data/demo-credentials backend python scripts/seed.py
docker compose cp backend:/app/data/demo-credentials ./.demo-credentials
python scripts/simulate.py --servers 100 --no-scenarios --duration 180
python scripts/bench_system.py --creds .demo-credentials
LOCUST_CREDS=.demo-credentials locust -f tests/performance/locustfile.py --host http://localhost:8000 \
  --users 100 --spawn-rate 20 --run-time 2m --headless
```

## V2 benchmark runs

The matched development benchmark reported V1 and V2 ingestion p95 of 1,949.73 and 1,832.09 ms over 300 SQLite requests per revision from 100 agents with workers disabled. Both runs completed with zero errors. This burst test exceeded the target. Earlier PostgreSQL results used a different workload and should be read separately. See the [V2 report](../reports/OPSMIND_V2_FINAL_REPORT.md) and its machine-readable artifacts.
