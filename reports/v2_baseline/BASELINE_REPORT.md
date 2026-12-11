# OpsMind V2 baseline

V1 revision `868d818`. The raw measurements are in this directory. Historical reports in the parent directory are retained.

- Python lint and typing passed. SQLite passed 131 tests, skipped five service-dependent checks, and measured 82% coverage. A fresh PostgreSQL 16.6 and Redis 7.4 run passed 33 tests, including migrations through 0003.
- Next.js lint, typing and production build passed. The build reported 102 kB first-load JavaScript shared by all routes.
- Synthetic Isolation Forest reproduced F1 0.771. The trained-model replay with the existing deterministic diagnosis provider detected 24 of 25 simulated scenarios and reproduced the 58-second mean and 90-second maximum for simulated memory leaks. The scenario and rule families are coupled.
- Semantic hybrid retrieval reproduced Recall@5 1.00 and MRR 0.9833 on 30 authored queries. Full reranking reached MRR 1.00 at 642.14 ms median on that baseline run.
- A worker-disabled SQLite HTTP benchmark sent 300 requests from 100 agents in three bursts. Its p95 was 1,949.73 ms with zero errors. The prior PostgreSQL production-like throughput and latency results measure a different workload.
- The V1 rerun did not include the historical Ollama, multi-shard throughput, pg_trgm query, browser fan-out, or agent overhead experiments.

Reproduce with `make lint typecheck test`, `bash scripts/test_storage.sh`, `npm run build` from frontend, and the evaluators in `ml_engine/training/train.py`, `ai_engine/evaluation/evaluate_diagnosis.py`, `rag_engine/evaluation/evaluate.py` and `scripts/benchmark.py`. Point reports and trained artifacts at a scratch directory when rerunning. The existing benchmark script writes to its checkout, so use an archived scratch checkout for historical runs.
