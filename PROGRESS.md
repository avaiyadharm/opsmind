# OpsMind — Implementation Progress

Last verified: 2026-12-09 (macOS x86_64, Python 3.11.15, Node 22, Docker 29)

## Current stage
All eight phases of the brief are implemented and verified, including a production-like Docker Compose run, a
real agent reporting into PostgreSQL, and evaluation on real telemetry. Everything still open is listed under
**Pending**; nothing here is claimed without having been run.

## Completed features
- **Agent**: CPU (`/proc/stat` deltas, primed at start-up), memory (`/proc/meminfo`), disk, network rates with
  counter-reset handling, link state from `/sys/class/net`, processes (no cmdline/env), system info, log tailing
  with redaction; thread pool, bounded producer/consumer queue, SQLite WAL outbox, batching, full-jitter backoff,
  heartbeats, graceful SIGTERM; systemd installer with resource limits. Verified on macOS (psutil) and in a Linux
  container (`/proc`, `/sys`).
- **Backend**: FastAPI modular monolith, 21 tables, 2 Alembic migrations, Argon2id, JWT + rotating refresh tokens
  with reuse detection, RBAC, org isolation, idempotent ingestion, log signatures/redaction, incident engine
  (grouping, cooldown, severity, evidence, timeline, transitions), alert rules, heartbeat monitor, retention,
  dependency graph, rate limiting, security headers, structured logs, Prometheus metrics, health/readiness,
  authenticated WebSockets with slow-client handling and cross-process fan-out through Redis, webhook
  notifications (HMAC-signed, retried, non-blocking), agent-heartbeat events.
- **Workers**: named priority queues with aging (`analyze:<shard>`, `ai`), in-memory and Redis implementations,
  retries with jitter, DLQ, visibility-timeout reaper, idempotency ledger, **sharded ML workers** (crc32 of
  server id), heartbeat-file health checks.
- **ML**: synthetic labelled generator, cleaning, **scale-free** leakage-free features, z-score / Isolation
  Forest / One-Class SVM / PyTorch autoencoder, FPR-constrained thresholds, registry with activation/rollback,
  online detector with debounce, NumPy fast path verified equal to the training pipeline, **per-host
  baselining**, refusal of models trained on a different feature set, LSTM vs baselines.
- **RAG / AI**: loaders, heading-aware chunking, MiniLM + offline hashing embedders, Qdrant, BM25, RRF,
  optional cross-encoder, injection-safe context building; provider adapters + circuit breaker, deterministic
  diagnoser, bounded 7-node workflow with verification, read-only assistant tools.
- **Evaluation tooling**: offline ML, scenario + diagnosis evaluation (detection delay, root-cause accuracy,
  citation validity, groundedness, injection, fabrication), real-telemetry replay, RAG retrieval, system
  benchmarks (WebSocket fan-out, incident latency, read queries, worker throughput), Locust.
- **Frontend**: Next.js 15, 13 pages + global search, dark/light, live charts, React Flow service map, streaming
  assistant, knowledge playground, ML analytics, RBAC-aware actions, simulation badges.
- **DevOps**: multi-stage non-root images, Compose (7 services + optional Ollama), Nginx config, Kubernetes
  manifests (schema-valid), GitHub Actions: lint, mypy, tests + coverage, **tests on PostgreSQL + Redis**,
  frontend build, **isolated Playwright E2E job**, Docker builds, dependency audit.

## Verified checks
| Check | Result |
|---|---|
| `ruff check .` / `mypy` | clean / 0 issues in 144 files |
| `pytest --cov` (SQLite) | 135 passed, 84 % coverage (every critical module ≥ 87 %) |
| backend + integration suite on PostgreSQL 16 + Redis 7.4 | 33/33 passed (incl. migration 0003) |
| frontend lint, typecheck, Prettier, production build | clean, 19 routes |
| Playwright E2E | 6/6 on a live stack and on a fresh isolated stack (`scripts/ci_e2e.sh`) |
| `actionlint` / `kubeconform -strict` | clean / 16/16 resources valid |
| Docker Compose | 7/7 services healthy; scenario replay → correct incidents + diagnoses |
| Real agent → Compose | 653 real samples stored; survived 2 backend restarts and a Docker Desktop crash |

## Measured results (docs/BENCHMARKS.md, docs/ML_EVALUATION.md, docs/RAG_EVALUATION.md)
- Agent 1.5–1.9 % of one core, 39 MiB.
- Ingestion p95 27.5 ms @ 100 agents, 32.5 ms @ 200 agents; Locust 35 ms; 0 errors.
- WebSocket: 100 % delivery to 500 clients, p95 161 ms. Incident created 66 ms after the confirming ingest.
- Analysis 79–103 events/s per ML shard; ≈1.8× with 2 shards. Online inference 5 ms/sample.
- Isolation Forest: offline F1 0.771 / FPR 1.1 %; scenarios 96 % detected; real-data alarms 20.9 → 4.9 per hour
  with per-host baselining (the two remaining alarms were real events).
- Diagnosis: 100 % citation-id validity and groundedness, 0 injection leaks, 2/2 fabricated claims caught.
- Hybrid RAG Recall@5 1.00. LSTM did not beat persistence → not used.
- Slow memory leaks: 58 s mean / 90 s worst with the new trend detector (was 110 / 350 s); 0 extra false alarms.
- Log search on 300k rows: 299 → 17 ms (count), 287 → 9.4 ms (page) with pg_trgm.
- Local LLM (qwen2.5:1.5b, CPU): runs end to end in the app (~63 s per diagnosis), 40 % top-1 vs 100 % for rules;
  stricter verification cut high-confidence claims 10 → 1 and invented causes on healthy data 5 → 0.

## Bugs found and fixed through verification
Latest round: Ollama thread oversubscription (5–10× slower) · near-valid LLM JSON discarded · LLM copying
past-incident causes · LLM confident causes with no anomaly · uncited assistant answers trusted ·
Compose reading the host-side LLM URL/model from `.env` (container pointed at itself).
Earlier: `gap_seconds` false alarms · max-F1 thresholds too noisy · naive SQLite datetimes shown as local time ·
rule/heartbeat values in the ML score · React render loop · `VARCHAR(32)` overflow on PostgreSQL only ·
coverage under-reporting async code · invalid CI YAML · Linux first CPU sample missing · workers popping and
re-queueing foreign tasks · **WebSocket clients missing ~50 % of events with 2 API processes** · baseline
threshold drifting down (and being inflated by incident onsets) · keep-alive race under burst load ·
missed gradual disk fills (`disk_z`) · cross-host false alarms (scale-free features + per-host baselining) ·
worker health checks failing (`pgrep` absent) · alarm rates divided by wall-clock instead of observed time.

## Pending / not done
- **Larger or hosted LLM not evaluated**: only qwen2.5:1.5b was run (approved download). It does not beat the
  rule-based diagnoser, which stays the default. A 7B+ model needs another ~4–5 GB download; a hosted model needs
  an API key and cost — both need your approval.
- **Public labelled dataset (NAB) not used** — download not approved.
- **Kubernetes** manifests are schema-validated (kubeconform) but not deployed — local cluster download not approved.
- CI workflows have not run on GitHub (nothing pushed; validated with actionlint and by running the same steps locally).
- Slow memory leaks: 58 s mean detection, above the 30 s target; leaks slower than ~3 pts / 3 min rely on alert rules.
- Real telemetry is ~1 h from one macOS machine, unlabelled; no Linux host monitored long-term.
- TimescaleDB not enabled (pg_trgm is).
- Assistant (chat) answers from an LLM are citation-checked but not claim-verified like incident diagnoses.

## Next steps
1. Approve a larger model (e.g. qwen2.5:7b, ~4.7 GB) or a hosted provider and re-run
   `python -m ai_engine.evaluation.evaluate_diagnosis --provider ollama --llm-model <model>`.
2. Push to GitHub and get CI green.
3. Run the agent on a Linux VM for a day and re-run `ml_engine.evaluation.real_telemetry` on that data.
4. Evaluate on a public labelled dataset (NAB) once the download is approved.
