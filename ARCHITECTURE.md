# OpsMind Architecture

OpsMind is a **modular monolith with separate worker processes**: one FastAPI codebase (`backend/app`) with
clear internal module boundaries, plus independent Python packages for the agent, ML, RAG and AI engines.
Telemetry ingestion is deliberately decoupled from expensive ML/LLM work through a priority task queue.

## 1. High-level design

```mermaid
flowchart LR
  subgraph Hosts["Monitored hosts (authorised)"]
    A1[OpsMind agent<br/>psutil + /proc] -->|HTTPS JSON batches<br/>Agent token| API
    SIM[Simulation mode<br/>virtual agents] -->|same API| API
  end
  subgraph Backend
    API[FastAPI API<br/>auth · validation · ingestion] --> PG[(PostgreSQL<br/>metrics · logs · incidents)]
    API -->|enqueue analyze/diagnose/index| Q[[Redis priority queue<br/>+ DLQ]]
    API <-->|pub/sub events| R[(Redis)]
    Q --> MLW[ML workers · one per shard<br/>online anomaly detection<br/>alert rules · heartbeats]
    Q --> AIW[AI worker<br/>RAG + diagnosis workflow<br/>document indexing]
    MLW --> INC[Incident engine<br/>grouping · severity · evidence]
    INC --> PG
    INC -->|diagnose task → ai queue| Q
    INC -->|webhook, HMAC-signed| NT[Notification receiver]
    AIW --> QD[(Qdrant vectors)]
    AIW --> LLM[LLM provider<br/>Ollama / hosted / rules]
    AIW --> PG
  end
  API -->|REST + WebSocket| FE[Next.js dashboard]
```

Key properties
* **Ingestion never waits for ML or LLM work.** `POST /metrics/batch` stores rows idempotently and enqueues an
  `analyze_metrics` task; if the queue is full (backpressure) telemetry is still stored and the skip is counted.
* **Monitoring survives AI outages.** The LLM sits behind a circuit breaker and falls back to a deterministic
  evidence-driven diagnoser; the vector DB failing degrades retrieval to BM25-only.
* **One code path for dev and prod.** Without Redis the same `TaskQueue` interface is served by an in-process
  priority queue and workers run as asyncio tasks inside the API (SQLite + embedded Qdrant for laptops).

## 2. Component responsibilities

| Component | Path | Responsibility |
|---|---|---|
| Agent | `agent/` | Collect CPU/memory/disk/network/process/log telemetry; buffer offline in SQLite; batch-send with backoff |
| API | `backend/app/api` | Auth, RBAC, validation, REST resources, WebSocket fan-out |
| Services | `backend/app/services` | Ingestion, incident engine, analysis, knowledge base, diagnosis, metrics aggregation |
| Workers | `backend/app/workers` | Queue implementations (memory/Redis), worker pool with retries, DLQ, idempotency ledger |
| ML engine | `ml_engine/` | Synthetic data, cleaning, features, 4 detector strategies, registry, evaluation, forecasting, online detector |
| RAG engine | `rag_engine/` | Loaders, chunker, embedders, BM25, Qdrant store, RRF fusion, reranker, context builder, evaluation |
| AI engine | `ai_engine/` | Provider adapters + circuit breaker, structured schema, bounded diagnostic workflow, verification, assistant |
| Frontend | `frontend/` | Next.js App Router dashboard (13 pages), live updates via WebSocket |

## 3. Data flow: telemetry → incident → diagnosis

```mermaid
sequenceDiagram
  participant Ag as Agent
  participant API
  participant DB as PostgreSQL
  participant Q as Queue
  participant ML as ML worker
  participant AI as AI worker
  participant UI as Browser
  Ag->>API: POST /metrics/batch (event_ids)
  API->>DB: INSERT ... ON CONFLICT (event_id) DO NOTHING
  API-->>Ag: {accepted, duplicates}
  API->>Q: analyze_metrics(server, event_ids) prio=2
  API-->>UI: WS metrics.ingested
  Q->>ML: task
  ML->>ML: ring buffer → features → score vs per-host threshold → debounce (2 consecutive)
  ML->>DB: incident + evidence + timeline (one transaction)
  ML->>Q: diagnose_incident prio=severity
  ML-->>UI: WS incident.created
  Q->>AI: task
  AI->>DB: build evidence bundle (metrics, processes, log signatures, deps, similar incidents)
  AI->>AI: hybrid retrieval → LLM/rules → verification
  AI->>DB: ai_diagnoses row
  AI-->>UI: WS incident.diagnosed
```

## 4. Agent communication flow

1. First run: `POST /agents/register` with an **enrollment key** (per-org, stored hashed) → receives `agent_id` +
   a random **agent token** (stored as SHA-256 on the server, `0600` file on the agent).
2. Every tick (default 5 s): collectors run concurrently → event (UUID `event_id`) → bounded queue → SQLite outbox.
3. Sender thread drains the outbox in batches; on network/5xx/429 it backs off with full jitter; on 401/422 it stops.
4. Server acknowledges both new and duplicate ids, so retries after a timeout never duplicate rows (**at-least-once
   + idempotent receiver = effectively-once storage**).
5. Heartbeat every 30 s carries buffer depth/drops for the Settings → Agents view.

## 5. ML pipeline

```mermaid
flowchart LR
  G[Synthetic generator<br/>labelled scenarios] --> C[clean<br/>dedupe·order·validate·ffill]
  RD[Real/public CSV] --> C
  C --> F[features<br/>rolling·lags·z·gap ratio]
  F --> S[temporal split 60/20/20 per server]
  S --> T[fit strategies]
  T --> V[threshold on validation<br/>max F1 s.t. FPR ≤ 1%]
  V --> E[evaluate on test<br/>point + event metrics]
  E --> REG[registry: version · metrics · activate/rollback]
  REG --> ON[online detector<br/>ring buffer + NumPy fast path]
```

## 6. RAG pipeline

Upload → validation (extension + magic bytes + size) → text extraction → normalisation → SHA-256 dedupe →
heading-aware token chunking (500/75) → embeddings (MiniLM-L6, 384-d) → Qdrant (payload: org, doc, heading, page)
+ chunk text in PostgreSQL → query: BM25 ∥ vector (org-filtered) → Reciprocal Rank Fusion → optional
cross-encoder rerank → token-budgeted context with untrusted-data delimiters → LLM → citation verification.

## 7. Incident lifecycle

```mermaid
stateDiagram-v2
  [*] --> open: confirmed anomaly / alert rule / missing heartbeat
  open --> acknowledged
  open --> investigating
  acknowledged --> investigating
  investigating --> acknowledged
  open --> resolved
  acknowledged --> resolved
  investigating --> resolved
  resolved --> open: reopen
  resolved --> [*]: optional → knowledge base document
```

Grouping: anomalies on a server with an active incident seen within `incident_group_window_seconds` (10 min) join
it (occurrence count, merged contributors, severity may escalate → re-diagnosis). Cooldown suppresses a new
incident with the same fingerprint shortly after resolution.

## 8. Deployment architecture

Docker Compose: `postgres`, `redis`, `qdrant`, `backend` (API, 2 uvicorn workers, migrations on start),
`ml-worker` (analysis shard 0; add one worker per extra shard), `ai-worker` (scalable), `frontend` (Next.js
standalone), optional `ollama` profile. Workers report liveness through a heartbeat file refreshed by the
consumer loop (container healthcheck). Kubernetes manifests (optional) validate against the API schemas
with kubeconform. The agent runs on hosts, not in a container: a container's `/proc` describes the container namespace.

## 9. Failure handling

| Failure | Behaviour |
|---|---|
| Backend unreachable | Agent buffers to SQLite (bounded, oldest dropped & counted), retries with jittered backoff |
| Duplicate delivery | `UNIQUE(event_id)` + ON CONFLICT DO NOTHING; task ledger skips completed task keys |
| Worker crash mid-task | Redis in-flight ZSET with visibility deadline; reaper re-queues expired tasks |
| Task keeps failing | Exponential backoff retries, then dead-letter list (visible in Settings → System) |
| Queue saturated | Ingestion still stores telemetry; analysis skipped & counted (`analysis_dropped_backpressure`) |
| LLM down / slow / invalid JSON | Circuit breaker opens; deterministic rules produce a labelled report |
| Qdrant down | Retrieval falls back to BM25 |
| Redis down (API) | Rate limiter falls back to in-process buckets; dequeue loop backs off |
| Agent silent | Heartbeat monitor marks server offline and opens a missing-heartbeat incident |

## 10. Security boundaries

* Users: Argon2id passwords, 15-min JWT access token (memory only in the browser), rotating opaque refresh token
  in an httpOnly cookie with reuse detection (family revocation).
* Agents: per-agent random tokens (hashed), revocable; enrollment keys per organisation (hashed).
* Tenancy: every query is scoped by `organization_id`; cross-org resources return 404. Qdrant searches filter on
  `organization_id`.
* LLM boundary: logs/documents are untrusted data in delimited blocks; tools are read-only and allow-listed;
  the model cannot disable human review; claims are verified against evidence ids.
* Secrets are redacted on the agent and again on the server before storage or LLM use.

## V2 analysis delivery

```mermaid
sequenceDiagram
    participant Agent
    participant API
    participant PG as PostgreSQL
    participant Relay
    participant Redis
    participant ML
    Agent->>API: Telemetry batch
    API->>PG: Commit samples and outbox row
    API-->>Agent: Accepted and duplicate counts
    Relay->>PG: Lock eligible batch
    Relay->>Redis: Publish analysis job
    Relay->>PG: Record publication
    ML->>Redis: Atomically claim a lease
    ML->>PG: Commit scores, incidents, checkpoint and completion
    ML->>Redis: Acknowledge lease
```

The relay keeps one unfinished published batch per host. A publish without a committed receipt may be retried. Old incomplete publications are eligible for redelivery after 15 minutes. The database completion marker prevents repeat effects for the same batch. Redis ownership tokens fence retry and acknowledgement from obsolete leases. Analysis checkpoints restore the model's bounded raw window, trend, calibration scores and debounce state. Late arrivals remain available through historical queries.

Diagnosis publication, indexing and WebSocket fan-out still use separate delivery boundaries. See [V2 progress](V2_PROGRESS.md) and [deployment](docs/V2_DEPLOYMENT.md).

## V4 automatic AI delivery

Incident and knowledge services write an AI job in the same transaction as the initiating state. The relay publishes the job ID to the AI queue and records the publication. The worker uses that ID to claim its database row and completes it with the persisted effect. Administrators can replay jobs belonging to their organization. Replay closes the original job and creates a replacement with a new identity. Read the [V4 architecture decisions](docs/V4_ARCHITECTURAL_DECISIONS.md) for lock and cross-store limits.
