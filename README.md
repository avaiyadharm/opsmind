<h1 align="center"><picture><source media="(prefers-color-scheme: dark)" srcset="frontend/public/opsmind-logo-white.png"><img src="frontend/public/opsmind-logo-black.png" alt="OpsMind" width="374"></picture></h1>
<p align="center"><strong>AI-Powered Infrastructure Intelligence Platform</strong></p>
<p align="center">Collect host telemetry, detect anomalies, and investigate incidents with cited evidence.</p>

<p align="center">
  <a href="reports/OPSMIND_V4_FINAL_REPORT.md"><img alt="Project milestone V4" src="https://img.shields.io/badge/milestone-V4-475569"></a>
  <a href="https://github.com/avaiyadharm/opsmind/actions/workflows/ci.yml"><img alt="CI on main" src="https://github.com/avaiyadharm/opsmind/actions/workflows/ci.yml/badge.svg?branch=main"></a>
  <a href="Makefile"><img alt="Python 3.11" src="https://img.shields.io/badge/Python-3.11-3776AB"></a>
  <a href="frontend/package.json"><img alt="Next.js 15" src="https://img.shields.io/badge/Next.js-15-111827"></a>
  <a href="LICENSE"><img alt="MIT license" src="https://img.shields.io/badge/license-MIT-475569"></a>
</p>

<p align="center">
  <a href="#video-demonstration">Watch Demo</a> ·
  <a href="https://opsmind-v4-demo.pages.dev/">Interactive Replay</a> ·
  <a href="#application-showcase">Showcase</a> ·
  <a href="#architecture">Architecture</a> ·
  <a href="#quick-start">Quick start</a> ·
  <a href="#docker-compose">Docker</a> ·
  <a href="#benchmarks-and-evaluation">Evaluation</a> ·
  <a href="#documentation">Documentation</a>
</p>

When a service slows down, the clues are often split across host metrics, process snapshots, logs, dependency maps, and past incident reports. OpsMind brings that evidence into one investigation workflow. Host agents stream telemetry to FastAPI, workers analyze it asynchronously, and the dashboard connects detected anomalies with the observations and runbooks an operator can use to investigate.

**OpsMind V4 is a production-oriented engineering project.** AI diagnoses present cited hypotheses for operator review. The system uses read-only diagnostic tools and leaves remediation to the operator.

## Video demonstration

[![Preview the latest OpsMind walkthrough](docs/demo/opsmind-demo-thumbnail.png)](docs/demo/opsmind-demo-preview.gif)

The 2-minute, 24-second walkthrough follows four simulated Linux hosts from streaming metrics through a detected CPU incident, cited investigation, and background job inspection. Ollama answers the general conversation on screen. OpsMind uses scoped data queries for the cited CPU ranking and deterministic rules for the incident diagnosis.

[Animated preview](docs/demo/opsmind-demo-preview.gif) · [Caption transcript](docs/demo/TRANSCRIPT.md) · [Recording guide](docs/demo/RECORDING_GUIDE.md)

## Interactive demo

[Explore the public replay](https://opsmind-v4-demo.pages.dev/) to replay a recorded CPU spike, inspect incident evidence, and explore service dependencies, model results, and job counts. This read-only replay uses recorded synthetic telemetry and deterministic diagnoses. Playback runs in the browser without an account or backend. [Deployment and maintenance guide](docs/demo/DEPLOYMENT.md)

## Application showcase

![Current infrastructure overview with synthetic Docker telemetry](docs/screenshots/latest/01-overview-dark.png)

| Evidence-based incident investigation | Conversational AI |
| --- | --- |
| ![Observed facts and advisory diagnosis](docs/screenshots/latest/08-incident-diagnosis.png) | ![Ollama conversation and cited fleet ranking](docs/screenshots/latest/09-ai-assistant.png) |

<details>
<summary>Browse the monitoring and engineering workspaces</summary>

| Monitoring | Investigation | Engineering |
| --- | --- | --- |
| [Server inventory](docs/screenshots/latest/02-server-inventory.png) | [Incident list](docs/screenshots/latest/07-incidents.png) | [ML analytics](docs/screenshots/latest/12-ml-analytics.png) |
| [Host detail](docs/screenshots/latest/03-server-detail.png) | [Knowledge retrieval](docs/screenshots/latest/10-knowledge-base.png) | [Job management](docs/screenshots/latest/14-job-management.png) |
| [Live metrics](docs/screenshots/latest/04-live-metrics.png) | [Service map](docs/screenshots/latest/11-service-map.png) | [Settings](docs/screenshots/latest/13-settings.png) |
| [Processes](docs/screenshots/latest/05-processes.png) | [Logs](docs/screenshots/latest/06-logs.png) | [Light theme](docs/screenshots/latest/15-overview-light.png) |
| [Mobile view](docs/screenshots/latest/16-overview-mobile.png) | | |

</details>

## V4 engineering highlights

| Result | Evidence and scope |
| --- | --- |
| Durable analysis, diagnosis, and document indexing | Transactional outboxes preserve pending work across broker publication failures. ML workers restore detector checkpoints, and organization admins can replay failed AI jobs. [Delivery sequence](ARCHITECTURE.md#v2-analysis-delivery) · [V4 AI outbox](ARCHITECTURE.md#v4-automatic-ai-delivery) · [Replay API](backend/app/api/routes/admin.py) |
| 49.8% lower top-K selection latency | Median **1.341 ms → 0.673 ms** for ranking CPU and memory on **4,000 prebuilt process rows**, selecting 10 per metric. This microbenchmark excludes collection, serialization, and transport. [Baseline](reports/v4_baseline/os_agent_metrics.json) · [V4 measurement](reports/v4_final/os_agent_metrics.json) |
| 102 → 8 Python dependency advisory entries | Comparison of the V3 and V4 dependency scans. Eight entries across Starlette and pytest remain under time-limited exceptions. The scan counts flagged package versions and does not establish exploitability. [V3 inventory](reports/v3_final/python_dependency_audit.json) · [V4 inventory](reports/v4_final/dependency_audit.json) |
| 158 Python tests passed, 6 skipped, 82% aggregate statement coverage | The recorded local PostgreSQL/Redis run passed **46 tests** on migration **0009**, before the late-delivery regression test was added. All **7 Chromium journeys** passed with simulated telemetry. All **6 hosted jobs** passed for the recorded V4 code commit. [Test record](reports/v4_final/test_results.json) · [Hosted verification](https://github.com/avaiyadharm/opsmind/actions/runs/48721575117) |

## Features

| Subsystem | What OpsMind implements |
| --- | --- |
| OS monitoring | Linux `/proc` collectors with portable `psutil` metrics for Linux and macOS. Concurrent collectors sample CPU, memory, disk, network, and processes. The agent reads configured logs and batches delivery with bounded queues, retry backoff, and a SQLite offline buffer. [Agent implementation](agent/) |
| Anomaly detection | Isolation Forest is the default detector. The engine tracks per-host calibration, rolling features, timestamp-aware memory and disk trends, and persistent detector state. Statistical baselines and One-Class SVM are available for comparison. [Online detector](ml_engine/online.py) · [Trend detector](ml_engine/trend.py) · [Checkpoint format](ml_engine/checkpoint.py) |
| Deep-learning experiments | The training harness evaluates a PyTorch autoencoder for anomaly detection and an LSTM for CPU and memory forecasting. The V4 forecast comparison favored persistence for CPU and a moving average for memory. [Anomaly comparison](reports/v4_final/synthetic_anomaly_comparison.json) · [Forecast comparison](reports/v4_final/lstm_forecast_comparison.json) |
| Hybrid RAG | BM25 keyword search and Qdrant vector search combine through Reciprocal Rank Fusion. MiniLM embeddings and adaptive cross-encoder reranking are optional. Retrieved chunks carry document, section, and page provenance where available. [Retrieval pipeline](rag_engine/pipeline.py) |
| Generative AI | Ollama, OpenAI-compatible, and Anthropic providers sit behind one interface. Diagnosis checks evidence references, distinguishes historical incidents from current observations, and falls back to deterministic rules if generation fails validation or is unavailable. [Diagnosis engine](ai_engine/diagnosis.py) · [Provider factory](ai_engine/providers/factory.py) |
| Distributed processing | Redis priority scheduling, leases, retries, dead-letter handling, transactional outboxes, and persistent detector checkpoints support worker recovery. Tenant-scoped AI replay creates a new delivery identity and records the action. [Worker implementation](backend/app/workers/) · [Reliability design](docs/DISTRIBUTED_SYSTEMS.md) |
| Operator dashboard | Authenticated WebSockets update fleet and incident views. Operators can inspect server metrics, logs, service dependency graphs, diagnoses, and knowledge documents. Administrators can review queues and retry failed AI jobs. [Frontend](frontend/app/) |
| Security controls | JWT access tokens, role-based permissions, organization-scoped access, agent credentials, and log redaction protect telemetry. AI tools are read-only. [Security design](docs/SECURITY.md) |

## Architecture

The FastAPI application and separate worker processes share PostgreSQL for application state. Each relevant state change and its corresponding outbox intent commit together. Dispatchers relay those committed intents to Redis.

```mermaid
flowchart LR
    Host["Linux and macOS agents"] --> Buffer[("SQLite agent outbox")]
    Buffer -->|HTTPS telemetry batches| API["FastAPI ingestion and control API"]
    UI["Next.js dashboard"] <-->|REST and authenticated WebSockets| API

    subgraph Storage["PostgreSQL"]
        Records[("Telemetry, incidents, documents, and diagnoses")]
        Analysis[("Analysis outbox")]
        AI[("AI outbox")]
        Checkpoints[("Detector checkpoints")]
    end

    API -->|"One ingest transaction"| Records
    API -->|"Same transaction"| Analysis
    API -->|"Document state and intent commit together"| AI
    Analysis --> Dispatcher["Outbox dispatchers"]
    AI --> Dispatcher
    Dispatcher --> Redis[("Redis task queues")]
    Redis --> ML["ML worker"]
    Redis --> Diagnosis["AI diagnosis worker"]
    Redis --> Index["Knowledge indexing worker"]
    ML -->|"Incident and diagnosis intent commit together"| AI
    ML <-->|Restore and persist| Checkpoints
    ML -->|"Persist scores and incidents"| Records
    Diagnosis -->|"Persist report"| Records
    Index -->|"Persist document status"| Records
    Index --> Embeddings["Embedding models"]
    Embeddings --> Vectors[("Qdrant")]
    Diagnosis <-->|Retrieve evidence| Vectors
    Diagnosis <-->|Structured generation| Provider["LLM providers or deterministic rules"]
    Diagnosis <-->|Check evidence references| Verify["Evidence verification"]
```

Delivery is **at least once**. A relay can publish a job again after a publication or receipt failure. Workers use durable job identities and database completion markers to make database effects idempotent. Qdrant writes have a separate transaction boundary. A retried index job rebuilds the affected document's vectors. [Detailed sequences and failure handling](ARCHITECTURE.md) · [V4 trade-offs](docs/V4_ARCHITECTURAL_DECISIONS.md)

## Computer science fundamentals

| Domain | Implementation |
| --- | --- |
| Operating systems | Threaded collectors read procfs and portable counters. A bounded producer-consumer queue decouples sampling from network I/O. [Agent monitor](agent/monitor.py) · [OS guide](docs/OS_CONCEPTS.md) |
| Object-oriented design | Collector factories, interchangeable anomaly strategies, repositories, and provider adapters isolate platform and dependency choices. [Design patterns](docs/OOP_PATTERNS.md) |
| Data structures and algorithms | Two bounded heaps select the top CPU and memory processes in **O(n log k)** time for small top-k requests. Fixed-size circular buffers retain recent samples for sliding-window statistics. An LRU cache bounds rate-limiter state, and local aging priority queues use heaps for scheduling. [Top-K collector](agent/collectors/process.py) · [Rolling windows](ml_engine/features/windows.py) · [Queues and caches](backend/app/core/structures.py) |
| Graph algorithms | Reverse-edge BFS estimates incident impact. DFS checks dependency cycles, and topological sorting orders service and diagnostic workflows. [Dependency graph](backend/app/core/structures.py) · [Diagnostic workflow](ai_engine/agents/workflow.py) |
| Databases | PostgreSQL transaction boundaries bind business effects to durable jobs. Unique event IDs deduplicate telemetry, and server/time indexes support historical lookups. [Database design and ER diagram](docs/DATABASE.md) |
| Networks and distributed systems | Authenticated HTTP batches, WebSocket subscriptions, and Redis-backed worker scheduling separate collection, presentation, and analysis. Job leases, retry backoff, and checkpoint restoration handle interrupted work. [Agent transport](agent/transport/) · [WebSocket routes](backend/app/websocket/routes.py) · [Distributed systems](docs/DISTRIBUTED_SYSTEMS.md) |
| ML and deep learning | Chronological splits preserve evaluation order. The project compares statistical baselines, Isolation Forest, One-Class SVM, and autoencoder reconstruction error, and tests LSTM forecasts against simple baselines. [Evaluation methodology](docs/ML_EVALUATION.md) |
| RAG and generative AI | BM25 and dense candidates are ranked with Reciprocal Rank Fusion. A bounded workflow gathers evidence, generates a structured response, and checks the cited evidence IDs. [Rank fusion](rag_engine/retrieval/fusion.py) · [Claim checks](ai_engine/claims.py) |
| Software engineering and DevOps | Regression tests exercise delivery failures and tenant boundaries. CI builds the frontend, verifies the Compose stack, and runs browser scenarios without paid credentials. [Test workflow](.github/workflows/ci.yml) · [Compose smoke test](scripts/test_compose.sh) |

## Technology stack

| Layer | Technologies |
| --- | --- |
| Core agent and API | Python 3.11, psutil, FastAPI, Pydantic, async SQLAlchemy, Alembic, HTTPX |
| Storage and messaging | PostgreSQL 16, Redis 7.4, Qdrant 1.12, SQLite for local development and the on-host buffer |
| Frontend | Next.js 15 App Router, React 19, TypeScript, Tailwind CSS, TanStack Query, Recharts, React Flow |
| Anomaly detection and retrieval | NumPy, pandas, SciPy, scikit-learn, BM25, Qdrant cosine search |
| Optional AI and research | Sentence Transformers, MiniLM and optional cross-encoder reranking, Ollama or hosted provider adapters, PyTorch autoencoder and LSTM experiments |
| Quality and deployment | Ruff, Mypy, Pytest, ESLint, Playwright, GitHub Actions, Docker Compose. Optional Nginx and Kubernetes configurations. |

## Repository structure

```text
agent/           Host collectors, offline buffer, and transport
backend/         FastAPI routes, database models, migrations, workers, and API tests
frontend/        Next.js dashboard and Playwright scenarios
ml_engine/       Features, detectors, forecasting, and evaluation
rag_engine/      Document processing, retrieval, and relevance evaluation
ai_engine/       Providers, diagnosis, evidence checks, and workflow
knowledge_base/ Bundled runbooks and historical examples
infrastructure/ Container builds, reverse proxy, and Kubernetes manifests
scripts/         Demo seeding, simulator, benchmarks, and CI helpers
tests/           Unit, integration, and performance tests
docs/            Architecture, operational guides, and screenshots
reports/         Versioned measurements and evaluation artifacts
```

## Quick start

Run the setup commands from the repository root. `make setup` invokes **Python 3.11** explicitly. **Node.js 22** is the runtime tested in CI.

```bash
git clone https://github.com/avaiyadharm/opsmind.git
cd opsmind
python3.11 --version
node --version
test -f .env || cp .env.example .env
make setup
make train
make seed
```

A fresh local checkout uses SQLite and in-process workers. The default diagnosis provider uses deterministic rules. For a lightweight demo, set `OPSMIND_EMBEDDING_BACKEND=hashing` in `.env`.

Start these commands in three terminals, each from the repository root.

| Terminal | Command |
| --- | --- |
| Backend and in-process workers | `make dev-backend` |
| Next.js dashboard | `make dev-frontend` |
| Simulated agents and historical backfill | `make simulate` |

Open [the dashboard](http://localhost:3000) and sign in as `admin@opsmind.local` with the `admin_password` value from the generated, Git-ignored `.demo-credentials` file. The seed also creates operator and viewer accounts. Open [the API reference](http://localhost:8000/docs) or follow the [demo walkthrough](docs/API_AND_DEMO.md).

To collect real telemetry, run the agent directly on an authorized Linux or macOS host. See the [agent enrollment example](docs/API_AND_DEMO.md#3-reproducible-end-to-end-demo-walkthrough) and [Linux service installer](agent/install.sh).

## Docker Compose

From the repository root, prepare `.env` if needed. Set `POSTGRES_PASSWORD` to a random URL-safe value and `OPSMIND_JWT_SECRET` to a separate random secret, for example with `python3.11 -c 'import secrets; print(secrets.token_urlsafe(48))'`. Keep both values local.

```bash
test -f .env || cp .env.example .env
# After setting POSTGRES_PASSWORD and OPSMIND_JWT_SECRET:
docker compose up -d --build --wait --wait-timeout 150
docker compose ps
curl -fsS http://localhost:8000/ready
```

Compose starts PostgreSQL, Redis, Qdrant, FastAPI, separate ML and AI workers, and Next.js. The API applies migrations at startup and trains an initial synthetic model when the model volume is empty. For the demo, seed the stack and copy the credentials to the host.

```bash
docker compose exec -e OPSMIND_DEMO_CREDENTIALS_FILE=/app/data/demo-credentials backend python scripts/seed.py
docker compose cp backend:/app/data/demo-credentials ./.demo-credentials
chmod 600 .demo-credentials
# Use the host environment from Quick start, or run make setup first.
make simulate
```

Use [the dashboard](http://localhost:3000) and the generated demo credentials to sign in. The simulator streams continuously until you stop it with Ctrl+C. Run `docker compose down` to stop the stack while retaining named volumes.

| Mode | Configuration |
| --- | --- |
| Lightweight | Set `OPSMIND_EMBEDDING_BACKEND=hashing` and `OPSMIND_LLM_PROVIDER=deterministic` for CPU-light retrieval and rules-based diagnosis. |
| Semantic retrieval | Set `WITH_DL=true` and `OPSMIND_EMBEDDING_BACKEND=sentence-transformers` in `.env`, then rebuild with `docker compose up -d --build`. This installs optional dependencies and requires MiniLM weights at first use or an available model cache. Host development uses `make setup-dl`. |
| Optional local LLM | Set `OPSMIND_LLM_PROVIDER=ollama` and choose `OPSMIND_LLM_MODEL`, then use `docker compose --profile llm up -d`. Pull the chosen model explicitly, for example `docker compose exec ollama ollama pull qwen2.5:1.5b`. Containers connect through `COMPOSE_LLM_BASE_URL` (default `http://ollama:11434`). |

After a source change, rebuild the affected services with `docker compose --profile llm up -d --build` when using Ollama.

See [environment settings](.env.example), the [deployment guide](docs/V2_DEPLOYMENT.md), and the [Compose verification script](scripts/test_compose.sh).

## Benchmarks and evaluation

### Operational benchmarks

| Experiment | Measured result |
| --- | --- |
| **V4 PostgreSQL burst** | **4.90 s p95**, **0 reported request errors**, 100 simulated agents and 300 requests across three bursts. The loopback workload ran with workers disabled on a resource-contended development machine and missed the 200 ms target. [Raw measurement](reports/v4_final/system_metrics.json) · [Method and limits](docs/V4_PERFORMANCE_AND_CAPACITY.md) |
| **V4 top-K microbenchmark** | **1.341 ms → 0.673 ms median** on 4,000 identical prebuilt process rows, 49.8% lower selection latency. [Benchmark script](scripts/benchmark_process_selection.py) · [Measured result](reports/v4_final/os_agent_metrics.json) |
| **Historical V1 Compose load** | **27.5 ms API p95 at 100 agents** and **32.5 ms at 200 agents** during 180-second simulator runs. Historical WebSocket fan-out reached **500 clients** with **161 ms p95** delivery latency. [V1 benchmark methods and results](docs/BENCHMARKS.md) |
| **Historical V1 agent and inference** | **1.5–1.9% of one CPU core**, **39 MiB RSS**, and **5 ms p50** online ML inference on the recorded development machine. [V1 benchmark methods and results](docs/BENCHMARKS.md) |

The V1 simulator ran a sustained workload against Compose. The V4 burst sent 100 concurrent requests each round against loopback PostgreSQL with workers disabled. The workload, concurrency pattern, and resource conditions differ, so these results cannot isolate a version-to-version latency change.

### Anomaly detection and forecasting

| Evaluation | What the results show |
| --- | --- |
| **Historical synthetic** | Offline F1 was **0.7713** for Isolation Forest, **0.9165** for One-Class SVM, **0.8848** for the autoencoder, and **0.4475** for z-score on the historical split. [Historical detector comparison](reports/detector_comparison.md) |
| **V4 synthetic** | On a different two-server split with 1,200 test rows, z-score led at **0.7048 F1**. The autoencoder had **100% precision** but **14.29% recall**, flagging 11 of 77 positive samples. The candidates also had different training supervision, which limits the comparison. [V4 detector comparison](reports/v4_final/synthetic_anomaly_comparison.json) |
| **V4 public data** | On three NAB CPU series, causal Isolation Forest recalled **2.99%** of labeled points on one EC2 series and detected the ASG case **18 h 40 min** into its labeled window. One EC2 test split contained no positive cases. The pilot showed poor point recall and insufficient evidence for detector promotion. [NAB comparison](reports/v4_final/nab_detector_comparison.json) |
| **Historical real telemetry** | In **653 unlabeled readings** from one development Mac, per-host calibration reduced Isolation Forest alerts from **20.94 to 4.91 per hour**. Alert frequency on a short recording does not establish accuracy. [Real telemetry replay](reports/real_telemetry_evaluation.md) |
| **V4 forecasting** | For a six-sample horizon, CPU persistence achieved **3.328 MAE** versus **3.8905** for LSTM. The memory moving average achieved **0.5238 MAE** versus **0.5529** for LSTM. The simplest baselines performed better on the corresponding held-out traces. [Forecast measurements](reports/v4_final/lstm_forecast_comparison.json) |

Isolation Forest remains the online default. The synthetic and public-data pilots use different data and cannot establish generalization across hosts. Independent labels and longer traces are needed before changing that default.

### Retrieval and diagnostic accuracy

- **V4 retrieval.** Hybrid MiniLM achieved **100% Recall@5**, **0.9833 MRR**, and **20.99 ms median search latency** on 30 project-authored questions over 50 chunks. Reranking raised MRR to **1.0** at about **1.48 s median**. Recall measures whether labeled documents appeared in the retrieved set. Answer accuracy needs separate validation. The evaluation harness accepts external relevance judgments indexed by corpus-relative document paths. [Measured retrieval](reports/v4_final/rag_evaluation_minilm.json) · [Evaluation harness](rag_engine/evaluation/evaluate.py)
- **Historical diagnosis.** The reported **40%** top-1 score mixed two output sources. Qwen-generated reports scored **25% (3/12)** and deterministic fallbacks scored **3/3**. These counts were recomputed from saved historical cases. [V4 diagnosis analysis](reports/OPSMIND_V4_FINAL_REPORT.md) · [Historical cases](reports/diagnosis_evaluation_llm.json)

## Testing and CI/CD

Run these commands from the repository root after `make setup`.

```bash
make lint typecheck test-cov
npm --prefix frontend run lint
npm --prefix frontend run format:check
npm --prefix frontend run typecheck
npm --prefix frontend run build
(cd frontend && npx playwright install chromium)
PYTHON="$PWD/.venv/bin/python" bash scripts/ci_e2e.sh
```

The browser script boots a fresh local stack, seeds the demo, and sends simulated telemetry through the live API. The PostgreSQL/Redis CI job separately applies Alembic migrations and runs backend and integration tests against real services. The Compose job verifies the health of the container stack and the frontend API proxy. The Python dependency gate blocks newly reported or expired findings and uploads the scan inventory. [Exact workflow](.github/workflows/ci.yml) · [Verification record](reports/v4_final/test_results.json)

The latest checked `main` run passed all six jobs at commit `2839aa0`. The numerical test results above refer to the recorded V4 local runs and the hosted verification of code commit `278fb7a`. The header badge tracks subsequent runs. [Latest checked main run](https://github.com/avaiyadharm/opsmind/actions/runs/48724321463) · [Recorded V4 code run](https://github.com/avaiyadharm/opsmind/actions/runs/48721575117)

## Security and limitations

- **Access and input handling.** OpsMind uses JWT authentication, role-based authorization, tenant-scoped queries, and credential redaction for logs. AI tools are read-only and treat retrieved content as untrusted data. The Python audit has eight documented exceptions for Starlette and pytest, with review due January 11, 2027. [Security design](docs/SECURITY.md) · [Exception policy](reports/v4_final/python_audit_exceptions.json)
- **Accuracy and scale.** Independent ML labels and real telemetry coverage are limited. The RAG corpus is small, historical Qwen diagnosis accuracy was low, and V4 capacity with active workers remains unverified at large scale. [Evaluation and benchmark limits](reports/OPSMIND_V4_FINAL_REPORT.md)
- **Storage and deployment.** AI provider and vector operations can extend database transactions. Full PostgreSQL–Qdrant reconciliation is pending. The 16 Kubernetes resources rendered locally, with live cluster deployment and validation still pending. [Architecture decisions](docs/V4_ARCHITECTURAL_DECISIONS.md) · [Completion matrix](docs/V4_COMPLETION_MATRIX.md)

## Documentation

| Topic | Guide |
| --- | --- |
| Architecture and APIs | [Architecture and sequences](ARCHITECTURE.md) · [API and demo](docs/API_AND_DEMO.md) |
| Computer science fundamentals | [Operating systems](docs/OS_CONCEPTS.md) · [OOP](docs/OOP_PATTERNS.md) · [Data structures and algorithms](docs/DSA.md) |
| ML and deep learning | [Evaluation methodology](docs/ML_EVALUATION.md) · [Public dataset protocol](docs/V2_DATASETS.md) |
| RAG and generative AI | [Retrieval evaluation](docs/RAG_EVALUATION.md) · [Diagnosis evaluation](reports/diagnosis_evaluation_llm.md) · [Assistant runtime](docs/AI_ASSISTANT_RUNTIME.md) |
| Distributed systems | [Delivery guarantees and scaling](docs/DISTRIBUTED_SYSTEMS.md) · [V4 architecture decisions](docs/V4_ARCHITECTURAL_DECISIONS.md) |
| Database engineering | [ER diagram, indexes, and storage](docs/DATABASE.md) |
| Security | [Security model](docs/SECURITY.md) · [Dependency inventory](reports/v4_final/dependency_audit.json) |
| Deployment | [Docker and deployment guide](docs/V2_DEPLOYMENT.md) · [Optional Kubernetes manifests](infrastructure/kubernetes/README.md) |
| Benchmarks and project status | [Historical benchmarks](docs/BENCHMARKS.md) · [V4 engineering report](reports/OPSMIND_V4_FINAL_REPORT.md) · [V4 progress](V4_PROGRESS.md) |
| Interview preparation | [Technical interview guide](docs/INTERVIEW_PREP.md) |

**Development history.** V1 established host monitoring, anomaly detection, diagnosis, and the dashboard. V2 added analysis recovery, timestamp-aware trends, and the public-data pilot. V3 stabilized dependencies and expanded the public CPU experiments. V4 added durable AI delivery, administrative replay, and the current evaluation evidence. [V1 project record](PROGRESS.md) · [V2 report](reports/OPSMIND_V2_FINAL_REPORT.md) · [V3 report](reports/v3_final/OPSMIND_V3_REPORT.md) · [V4 report](reports/OPSMIND_V4_FINAL_REPORT.md)

## License

[MIT](LICENSE)
