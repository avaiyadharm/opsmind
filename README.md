# OpsMind — AI-Powered Infrastructure Monitoring, Anomaly Detection & Root Cause Analysis Platform

OpsMind is a production-oriented, full-stack AIOps platform that unifies OS-level telemetry collection, asynchronous ingestion, machine-learning anomaly detection, hybrid Retrieval-Augmented Generation (RAG), evidence-grounded AI diagnosis, and real-time visualization.

> **Advisory AI Principle:** AI-generated diagnoses and recommendations are presented strictly as *hypotheses* backed by verifiable evidence IDs (`M1`, `P1`, `L1`, `D1`), never as confirmed root causes, and never execute automated remediation commands.

---

## Problem Statement & Objectives

When production infrastructure degrades, engineers must correlate CPU/memory/disk/network metrics, process snapshots, application logs, service dependency topologies, historical incidents, and runbooks across fragmented tools.

OpsMind solves this by combining:
1. **Cross-platform OS Monitoring Agents (`agent/`)** with Linux `/proc` parsing, `psutil` portability, bounded producer-consumer queues, and SQLite offline buffering.
2. **Asynchronous Ingestion & Worker Pipeline (`backend/`)** separating low-latency telemetry ingestion from stateful ML analysis and horizontally scalable AI diagnosis.
3. **Trained Machine Learning Anomaly Engine (`ml_engine/`)** comparing statistical Z-score baselines, Isolation Forest, One-Class SVM, and PyTorch Autoencoders without temporal leakage.
4. **Hybrid RAG & Verification Engine (`rag_engine/`, `ai_engine/`)** combining dense Qdrant cosine search, sparse BM25 keyword retrieval, Reciprocal Rank Fusion (RRF), optional cross-encoder reranking, bounded topological workflows, prompt-injection sanitization, and claim verification.
5. **Enterprise SaaS Dashboard (`frontend/`)** built with Next.js 15 App Router, Tailwind CSS, Recharts, React Flow, and authenticated WebSockets (dark and light themes).

---

## System Architecture

```mermaid
flowchart LR
    Agent["OS Agents (Linux /proc & macOS)<br/>ThreadPool + SQLite Outbox"] -- "HTTPS / JSON" --> API["FastAPI Ingestion & Control Plane"]
    API --> DB[("PostgreSQL / SQLite")]
    API --> Redis[("Redis Priority ZSET Queue & Pub/Sub")]
    Redis --> MLW["ML Worker<br/>(Isolation Forest / AE / Alert Rules)"]
    MLW --> DB
    MLW -- "incident.created" --> Redis
    Redis --> AIW["AI Worker<br/>(Hybrid RAG + Bounded Workflow)"]
    AIW --> Qdrant[("Qdrant Vector DB")]
    AIW --> LLM["Ollama / Hosted LLM / Deterministic Rules"]
    API <-- "REST + Authenticated WebSockets" --> UI["Next.js 15 Dashboard"]
```

See [ARCHITECTURE.md](ARCHITECTURE.md) for data-flow sequence diagrams, database ER diagram, incident lifecycle, and security boundaries.

---

## Application Screenshots

> Captured directly from the running OpsMind application (`admin@opsmind.local`, simulated telemetry clearly badged `SIMULATED`).

| Infrastructure Overview (Dark Mode) | Infrastructure Overview (Light Mode) |
|---|---|
| ![Overview Dark](docs/screenshots/v4/01-overview-dark.png) | ![Overview Light](docs/screenshots/v4/02-overview-light.png) |

| Incident AI Diagnosis & Evidence | Server Telemetry & Processes |
|---|---|
| ![Incident Diagnosis](docs/screenshots/v4/04-incident-diagnosis.png) | ![Server Detail](docs/screenshots/v4/03-server-detail.png) |

| Evidence-Backed AI Assistant | Service Dependency Map |
|---|---|
| ![AI Assistant](docs/screenshots/v4/05-ai-assistant.png) | ![Service Map](docs/screenshots/v4/06-service-map.png) |

| ML Analytics & Model Comparison |
|---|
| ![ML Analytics](docs/screenshots/v4/07-ml-analytics.png) |

![Organization job queue with simulated demo data](docs/screenshots/v4/08-analysis-queue.png)

---

## Technology Stack

| Layer | Technologies |
|---|---|
| **Frontend** | Next.js 15 (App Router), React 19, TypeScript, Tailwind CSS, Radix UI primitives, Recharts, React Flow (`@xyflow/react`), TanStack Query, Zustand, Framer Motion, Playwright |
| **Backend** | Python 3.11+, FastAPI, Uvicorn, Pydantic v2, SQLAlchemy 2 (async), Alembic, HTTPX, WebSockets |
| **OS Agent** | Python, `psutil`, Linux `/proc` (`procfs.py`), `ThreadPoolExecutor`, `queue.Queue`, SQLite WAL outbox |
| **ML / Deep Learning** | NumPy, Pandas, Scikit-learn, SciPy, Joblib, PyTorch (Autoencoder & LSTM forecasting evaluation) |
| **GenAI & RAG** | Qdrant (`qdrant-client`), `rank-bm25`, Sentence Transformers (`all-MiniLM-L6-v2`, `ms-marco-MiniLM-L-6-v2`), Ollama / OpenAI-compatible / Anthropic adapters + deterministic rules fallback |
| **Infrastructure & CI** | PostgreSQL 16, Redis 7.4, Qdrant v1.12, Docker, Docker Compose, Nginx, Kubernetes manifests, GitHub Actions, Ruff, Mypy, Pytest, Locust |

---

## Quick Start (Local Development)

### 1. Prerequisites
- Python `3.11+`
- Node.js `20+` / `22+`
- Optional: Docker & Docker Compose, Ollama (for local LLM inference)

### 2. Install Dependencies
```bash
cp .env.example .env
make setup
```
*(To install optional PyTorch + SentenceTransformers for Autoencoder, LSTM, and MiniLM embeddings: `.venv/bin/pip install -r requirements-dl.txt`.)*

### 3. Seed Demo Data & Train ML Models
```bash
make train
make seed
```
Demo login credentials (`admin@opsmind.local`, `operator@opsmind.local`, `viewer@opsmind.local`) and the agent enrollment key are written to `.demo-credentials` (`chmod 600`, git-ignored).

### 4. Start Backend, Frontend, and Simulated Telemetry
```bash
# Terminal 1 — FastAPI backend + in-process workers
make dev-backend

# Terminal 2 — Next.js dashboard
make dev-frontend

# Terminal 3 — Simulated telemetry (4 servers + 6 anomaly scenarios)
make simulate
```
Open `http://localhost:3000`.

### 5. Run the Real OS Monitoring Agent (Host)
Run the agent directly on an authorized Linux or macOS host (never inside an isolated container when host `/proc` metrics are desired):
```bash
export OPSMIND_AGENT_BACKEND_URL=http://localhost:8000
export OPSMIND_AGENT_ENROLLMENT_KEY="<enrollment_key_from_.demo-credentials>"
.venv/bin/python -m agent.main            # or: python -m agent.main --once  (print one snapshot, no network)
```
On Linux, `sudo ./agent/install.sh <backend_url> <enrollment_key>` installs it as an unprivileged, resource-limited systemd service.

---

## Docker Compose Deployment

```bash
cp .env.example .env
# Set POSTGRES_PASSWORD and OPSMIND_JWT_SECRET in .env
docker compose up -d --build
# Seed the demo org; credentials go to the container's data volume, then copy them out (git-ignored name)
docker compose exec -e OPSMIND_DEMO_CREDENTIALS_FILE=/app/data/demo-credentials backend python scripts/seed.py
docker compose cp backend:/app/data/demo-credentials ./.demo-credentials
python scripts/simulate.py --backfill 15      # replays the demo scenarios through the real pipeline
```

**Operational settings** (environment variables, see `.env.example`):
- `OPSMIND_NOTIFY_WEBHOOK_URL`, `OPSMIND_NOTIFY_MIN_SEVERITY` (default `high`), `OPSMIND_NOTIFY_WEBHOOK_SECRET` —
  POST new/escalated incidents to a webhook, HMAC-SHA256 signed in `X-OpsMind-Signature`.
- `OPSMIND_ANALYSIS_SHARDS=N` — shard anomaly analysis by server; run `ml-worker` with `--shard 0 … N-1`.
- `OPSMIND_HOST_CALIBRATION_SAMPLES` (default 360 = 30 min) — warm-up before each server gets its own anomaly threshold.
- `OPSMIND_TREND_DETECTION` (default `true`) — slope-based detector for slow memory/disk growth.
- `OPSMIND_LLM_PROVIDER=ollama` + `docker compose --profile llm up -d ollama` + `docker compose exec ollama ollama pull qwen2.5:1.5b`
  — optional local LLM; set `OPSMIND_LLM_NUM_THREADS` to the CPUs Ollama may use. Containers reach it via
  `COMPOSE_LLM_BASE_URL` (default `http://ollama:11434`), not the host-side `OPSMIND_LLM_BASE_URL`.

The backend trains an Isolation Forest on first start (6,000 synthetic steps; the slim image has no PyTorch, so the autoencoder is not trained there). The ML Analytics page therefore shows the container's own measured evaluation, which differs from the 8,000-step host report below.

Services defined in [`docker-compose.yml`](docker-compose.yml): `postgres`, `redis`, `qdrant`, `backend`, `ml-worker` (`--concurrency 1`), `ai-worker` (scalable), `frontend`, and optional `ollama` (`--profile llm`). Optional Nginx reverse proxy and Kubernetes manifests live in [`infrastructure/nginx/nginx.conf`](infrastructure/nginx/nginx.conf) and [`infrastructure/kubernetes/`](infrastructure/kubernetes/README.md).

---

## Testing & Quality Checks

```bash
# Python lint (ruff), static types (mypy), and unit/integration/e2e tests with coverage
make lint
make typecheck
make test-cov

# Frontend production build + Playwright E2E (requires running backend + frontend + seeded DB)
cd frontend && npm run build
make test-e2e
```

**Verified Test Results:**
- **Ruff (`ruff check .`)**: 0 errors
- **Mypy (`mypy`)**: 0 errors across 144 source files
- **Pytest (`pytest -q -p no:logging --cov`)**: **135 passed**, **84 % total statement coverage** (knowledge 97 %, analysis 96 %, ingestion 95 %, queue 93 %, incidents 90 %, diagnosis 90–96 %, auth 87 %)
- **Same suite on PostgreSQL + Redis** (`OPSMIND_TEST_DATABASE_URL=… OPSMIND_TEST_REDIS_URL=… pytest backend/tests tests/integration`): 33/33 pass, including migration 0003, real-Redis queue, crash-recovery and cross-process WebSocket tests
- **Frontend (`npm run lint && npm run typecheck && npm run build`)**: 0 warnings/errors, all 19 Next.js routes built
- **Playwright E2E**: **6/6 passed**, also from a completely fresh isolated stack via `scripts/ci_e2e.sh` (the CI `e2e` job)
- **CI/infra validation**: workflow passes `actionlint`; Kubernetes manifests 16/16 valid (`kubeconform -strict`)
- **Docker Compose**: all 7 services healthy; migrations apply on PostgreSQL 16; seed + scenario replay produce the expected incidents and diagnoses via the separate ML/AI workers
- **Real agent → PostgreSQL**: the agent on this Mac reported 653 real samples into the Compose stack, surviving two backend restarts and a Docker Desktop crash via its SQLite buffer; the Linux `/proc` + `/sys` path was verified in a Linux container

---

## Measured Benchmark & Evaluation Results

All results below were measured locally on `macOS-26.6.2-x86_64` (16 logical / 8 physical cores, 64 GB RAM, Python 3.11.15). Synthetic data does not represent production performance.

### Operational Benchmarks ([docs/BENCHMARKS.md](docs/BENCHMARKS.md))
| Metric | Target | Measured | Status |
|---|---|---|---|
| Agent CPU overhead (5 s interval) | < 2.0% | **1.5–1.9 %** of one core, 39 MiB RSS | PASS |
| Metrics API p95 (Compose) | < 200 ms | **27.5 ms @ 100 agents, 32.5 ms @ 200 agents**; Locust 100 users: 35 ms; 0 errors | PASS |
| Simulated agents supported | ≥ 100 | **200 agents**, 7,199 events / 180 s | PASS |
| Anomaly detection delay | < 30 s | abrupt anomalies **5–10 s**; slow memory leaks **58 s mean / 90 s worst** with the trend detector (was 110 / 350 s) | PARTIAL |
| RAG Recall@5 (MiniLM hybrid) | > 80% | **100 %** (MRR 0.983; 30 self-authored queries) | PASS |
| Test coverage | > 80% | **84 %** (135 tests; every critical module ≥ 87 %) | PASS |
| Log search on 300k rows | — | **299 → 17 ms** (count), **287 → 9 ms** (page) with `pg_trgm` | — |
| WebSocket fan-out | — | **100 % delivery** to 500 clients, p95 161 ms | — |
| Incident pipeline | — | incident 66 ms after confirming ingest; diagnosis +37 ms | — |
| Analysis throughput | — | 79–103 events/s per ML shard; **≈1.8× with 2 shards** | — |
| Online inference | — | **5.0 ms** p50 per sample (was 26 ms) | — |

### Anomaly detectors — synthetic, scenario and real-data views ([reports/detector_comparison.md](reports/detector_comparison.md))
| Detector | Offline F1 (synthetic) | Scenarios detected | Memory-leak delay | Real alarms/h, fleet threshold → per-host baseline |
|---|---|---|---|---|
| `isolation_forest` (default, unsupervised) | 0.771 | 96 % | 110 s | 20.9 → **4.9** |
| `one_class_svm` (semi-supervised) | 0.917 | 100 % | 33 s | 46.3 → 7.4 |
| `autoencoder` (PyTorch, semi-supervised) | 0.885 | 100 % | 27 s | 5.5 → 7.4 |
| `zscore` (baseline) | 0.448 | 100 % | 27 s | 14.3 → 4.9 |

Synthetic "normal" data turned out too clean to separate detectors (0 false alarms each); replaying ~1 h of **real
telemetry from this machine** did, exposing cross-host false alarms that per-host baselining fixes. The two
Isolation Forest alarms left on real data are real events (Docker Desktop crashing, waking from sleep).
Diagnosis evaluation ([reports/diagnosis_evaluation.md](reports/diagnosis_evaluation.md)): 100 % citation-id
validity and groundedness, 0 prompt-injection leaks, 2/2 fabricated LLM claims caught by the verifier.
A real local LLM (qwen2.5:1.5b via Ollama, [reports/diagnosis_evaluation_llm.md](reports/diagnosis_evaluation_llm.md))
was evaluated and run inside the deployed app: it mostly copied causes from *past* incident reports, which led to
new verifier checks (high-confidence claims 10 → 1, confident causes on healthy data 5 → 0).

See [docs/ML_EVALUATION.md](docs/ML_EVALUATION.md) (methodology, caveats, forecasting: persistence beat the LSTM) and [docs/RAG_EVALUATION.md](docs/RAG_EVALUATION.md) (sparse vs dense vs hybrid vs reranked).

---

## Additional Documentation

- [ARCHITECTURE.md](ARCHITECTURE.md) — system design, Mermaid diagrams, data flows, incident lifecycle, failure handling, security boundaries
- [docs/OS_CONCEPTS.md](docs/OS_CONCEPTS.md) · [docs/OOP_PATTERNS.md](docs/OOP_PATTERNS.md) · [docs/DSA.md](docs/DSA.md) — where each concept lives in the code, with complexities
- [docs/DATABASE.md](docs/DATABASE.md) — ER diagram and indexing strategy
- [docs/DISTRIBUTED_SYSTEMS.md](docs/DISTRIBUTED_SYSTEMS.md) — delivery guarantees, priorities, scaling path
- [docs/ML_EVALUATION.md](docs/ML_EVALUATION.md) · [docs/RAG_EVALUATION.md](docs/RAG_EVALUATION.md) · [docs/BENCHMARKS.md](docs/BENCHMARKS.md) — measured results and methods
- [docs/API_AND_DEMO.md](docs/API_AND_DEMO.md) — REST/WebSocket reference and demo walkthrough (live OpenAPI at `/docs`)
- [docs/SECURITY.md](docs/SECURITY.md) · [docs/DECISIONS.md](docs/DECISIONS.md) — security model and architecture decision log
- [docs/INTERVIEW_PREP.md](docs/INTERVIEW_PREP.md) — technical interview Q&A for every major concept
- [PROGRESS.md](PROGRESS.md) — implementation status, verified checks, known limitations

`docs/CONCEPTS_AND_ALGORITHMS.md` and `docs/ML_AND_RAG_EVALUATION.md` are earlier condensed versions of the split documents above.

---

## Known Limitations & Future Improvements

- **SQLite write lock under high agent concurrency**: Local development defaults to SQLite, where 100 concurrent writers serialize on a single lock (p95 1.1–2.5 s). The Compose stack measured 27.5 ms p95 at 100 agents.
- **Slow memory leaks** are detected in 58 s on average (90 s worst) by the trend detector, still above the 30 s target; leaks slower than ~3 points per 3 minutes rely on threshold alert rules.
- **Evaluation data**: labelled metrics come from a synthetic generator and a small self-authored query set; real telemetry is ~1 h from one development machine and unlabelled.
- **Small local LLMs are not good enough yet**: qwen2.5:1.5b via Ollama ran end to end but was less accurate (40 % vs 100 % top-1 root cause) and ~3,000× slower (63 s) than the rule-based diagnoser, so rules stay the default. Larger or hosted models are untested.
- **Cross-encoder CPU latency**: Jointly scoring 20 candidates with `ms-marco-MiniLM-L-6-v2` on CPU takes ~627 ms p50; disabled by default (`OPSMIND_ENABLE_RERANKER=false`).
- **Analysis is the throughput ceiling** (~80–100 events/s per ML shard vs ~1,300 events/s ingest); scale with `OPSMIND_ANALYSIS_SHARDS` and one ML worker per shard (measured ≈1.8× with 2). Changing the shard count re-warms moved servers.
- **Future improvements**: evaluate a 7B+ or hosted LLM, a public labelled dataset (e.g. NAB), TimescaleDB/partitioning, OpenTelemetry tracing, longer real-telemetry collection from Linux hosts, a real Kubernetes deployment.

---

## Security Considerations

- **Never commit** `.env`, `.demo-credentials`, API tokens, or private telemetry.
- Agent process collection omits command-line arguments and environment variables by default.
- Log ingestion redacts bearer tokens, JWTs, passwords, connection strings, and API keys before persistence or LLM prompting.
- All user routes enforce JWT auth, RBAC (`admin`, `operator`, `viewer`), and `organization_id` tenant isolation.
- Retrieved documents and logs are treated strictly as untrusted data and sanitized against prompt injection.

## License

MIT License — see [LICENSE](LICENSE).

## OpsMind V2

See the [V2 results](reports/OPSMIND_V2_FINAL_REPORT.md), [dataset protocols](docs/V2_DATASETS.md), [deployment guide](docs/V2_DEPLOYMENT.md) and [open work](V2_PROGRESS.md). V2 adds timestamp-aware trend detection, analysis delivery recovery, and a separately measured public-data pilot.

## OpsMind V3

The [V3 report](reports/v3_final/OPSMIND_V3_REPORT.md) covers the current stabilization and public CPU experiments. The [V3 tracker](V3_PROGRESS.md) lists open work. Earlier benchmark results describe the V1 and V2 runs identified in their reports.

## OpsMind V4

The [V4 report](reports/OPSMIND_V4_FINAL_REPORT.md) records durable AI delivery, process-ranking measurements and current dependency findings. The [V4 tracker](V4_PROGRESS.md) links to the open engineering gates.
