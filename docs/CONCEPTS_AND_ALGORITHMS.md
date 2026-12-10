# Engineering Concepts, Design Patterns & Algorithms

This document maps the computer science fundamentals implemented directly in OpsMind to their exact modules.

---

## 1. Operating Systems Concepts

| Concept | Implementation | Details |
|---|---|---|
| **Linux `/proc` Kernel Interface** | `agent/collectors/procfs.py` | Parses cumulative jiffies from `/proc/stat` (`CPU% = 1 - (Δidle + Δiowait) / Δtotal`), `ctxt`, `procs_running`, `MemTotal`/`MemAvailable` from `/proc/meminfo`, and 1/5/15-min run-queue averages from `/proc/loadavg`. |
| **Multithreading & Thread Pools** | `agent/monitor.py` | Uses a 4-worker `ThreadPoolExecutor` for parallel I/O-bound collector ticks (syscalls & `/proc` reads release the GIL) alongside dedicated `collector`, `sender`, and `heartbeat` threads. |
| **Producer-Consumer & Bounded Queues** | `agent/monitor.py`, `backend/app/workers/queue.py` | Agent uses `queue.Queue(maxsize=1024)` (thread-safe mutex + condition variables) with spill-to-disk backpressure into `SQLiteBuffer`. Backend uses `InMemoryTaskQueue` / `RedisTaskQueue` with `QueueFull` backpressure. |
| **Synchronization & Race Prevention** | `agent/buffering/sqlite_buffer.py`, `backend/app/core/structures.py`, `rag_engine/retrieval/vector_store.py`, `backend/app/workers/runner.py` | Mutex locks (`threading.Lock`) protect SQLite WAL access, LRU cache operations, and embedded Qdrant/SentenceTransformer forward passes; `asyncio.Lock` (`_serial`) serializes stateful per-server ML sliding windows. |
| **Multiprocessing / Worker Isolation** | `docker-compose.yml`, `backend/app/workers/main.py` | Separate OS processes for `backend` (API), `ml-worker` (`--kinds analyze_metrics --concurrency 1`), and horizontally scalable `ai-worker` (`--kinds diagnose_incident,index_document`). |
| **Graceful Process Termination** | `agent/monitor.py`, `backend/app/main.py`, `backend/app/workers/main.py` | `SIGINT`/`SIGTERM` handlers set `threading.Event` / `asyncio.Event` (`stop.wait(t)` wakes immediately without sleeping out the interval) and flush buffered events/in-flight work before exit. |
| **Rate Calculation & Counter Resets** | `agent/rates.py` | `CounterRate` computes `(curr - prev) / dt` for monotonic OS byte/packet counters and returns `None` on negative deltas (counter wrap/reset) or zero elapsed time. |
| **Least-Privilege Execution & Privacy** | `agent/collectors/process.py`, `infrastructure/docker/backend.Dockerfile` | Agent skips `cmdline` and `environ` to avoid capturing secrets; Docker images run as non-root `opsmind` (UID 10001) and `app`. |

---

## 2. Object-Oriented Programming & Design Patterns

| Pattern | Module | Purpose |
|---|---|---|
| **Strategy Pattern** | `ml_engine/anomaly_detection.py` | `AnomalyDetectionStrategy` ABC with interchangeable concrete implementations: `ZScoreStrategy`, `IsolationForestStrategy`, `OneClassSVMStrategy`, and `AutoencoderStrategy`. |
| **Factory Pattern** | `agent/collectors/base.py`, `ai_engine/providers/factory.py`, `rag_engine/embeddings/embedders.py` | `CollectorFactory` registers and instantiates OS collectors; `create_provider()` instantiates LLM adapters; `create_embedder()` selects `SentenceTransformerEmbedder` or `HashingEmbedder`. |
| **Adapter Pattern** | `ai_engine/providers/http_providers.py`, `ai_engine/providers/base.py` | Uniform `LLMProvider.complete()` async interface adapting Ollama, OpenAI-compatible APIs, Anthropic Messages API, and `ScriptedProvider` for tests. |
| **Observer Pattern** | `backend/app/services/events.py`, `backend/app/main.py` | `EventBus` (`bus.subscribe` / `bus.publish`) decouples domain mutations (`metrics.ingested`, `incident.created`, `incident.diagnosed`, `server.status`) from WebSocket and Redis pub/sub fan-out. |
| **Repository Pattern** | `backend/app/repositories/base.py`, `backend/app/repositories/domain.py` | `BaseRepository`, `ServerRepository`, and `IncidentRepository` encapsulate SQLAlchemy queries and enforce mandatory `organization_id` tenant scoping. |
| **Circuit Breaker Pattern** | `ai_engine/providers/base.py` | `CircuitBreaker` + `GuardedProvider` transitions `closed -> open -> half_open` after consecutive LLM failures (`threshold=3`, `reset_seconds=60`), preventing cascading timeouts. |

---

## 3. Data Structures & Algorithms (with Complexities)

| Structure / Algorithm | Location | Time Complexity | Space Complexity | Role in OpsMind |
|---|---|---|---|---|
| **LRU Cache with TTL** | `backend/app/core/structures.py` (`LRUCache`) | `get`/`put`: O(1) amortized; `invalidate(prefix)`: O(N) | O(capacity) | Caches `/dashboard/summary` bursts across concurrent operators (`capacity=256, ttl=15s`). |
| **Min-Heap Priority Queue with Aging** | `backend/app/core/structures.py` (`AgingPriorityQueue`), `backend/app/workers/queue.py` | `push` / `pop`: O(log N); `peek`: O(1) | O(N) | Schedules incident diagnosis by severity (`0=critical..4=info`) while aging (`priority + rate * enqueue_time`) guarantees starvation freedom. |
| **Circular Buffer & Sliding Windows** | `ml_engine/features/windows.py` (`RollingStats`, `ServerWindowState`) | `push` / Welford `update`: O(1); `robust_z` (median/MAD): O(W log W) | O(W) bounded (`W=60`) | Maintains bounded per-server telemetry history and computes rolling mean/variance/median/MAD without unbounded memory growth. |
| **Directed Dependency Graph (BFS / DFS)** | `backend/app/core/structures.py` (`DependencyGraph`) | `impacted_by` (BFS), `upstream_of` (iterative DFS), `find_cycle` (3-color DFS), `topological_order` (Kahn): O(V + E) | O(V + E) | Computes service blast radius, upstream root-cause candidates, and rejects cycles when declaring service dependencies. |
| **Topological Workflow Sort** | `ai_engine/agents/workflow.py` (`Workflow`) | Static order via `graphlib.TopologicalSorter`: O(V + E) | O(V + E) | Orders diagnostic agents (`monitoring -> log -> dependency -> knowledge -> diagnosis -> verification -> report`) with bounded retry loop. |
| **Token Bucket Rate Limiter** | `backend/app/core/structures.py` (`TokenBucket`), `backend/app/middleware/http.py` | `allow()`: O(1) | O(clients) | Protects API endpoints from per-IP bursts; switches to Redis sliding-window `ZSET` when Redis is configured. |
| **Reciprocal Rank Fusion (RRF)** | `rag_engine/retrieval/fusion.py` (`reciprocal_rank_fusion`) | O(M log M) where M = total candidate items | O(M) | Combines BM25 sparse ranks and Qdrant dense vector ranks via `sum(1 / (k + rank))` (`k=60`). |
| **Log Signature Extraction & Redaction** | `backend/app/services/log_parsing.py` | O(L) in line length L | O(L) | Normalizes IPs, UUIDs, paths, and numbers before hashing into 16-hex `event_signature` for duplicate collapsing; redacts bearer/JWT/passwords/API keys. |
| **Full-Jitter Exponential Backoff** | `agent/transport/backoff.py`, `backend/app/workers/runner.py` | O(1) | O(1) | Computes `uniform(0, min(cap, base * 2^attempt))` to prevent thundering-herd retries during backend/LLM recovery. |

---

## 4. Database Indexing & Query Strategy

Key indexes defined in `backend/app/models/entities.py` and `backend/migrations/versions/0001_initial_schema.py`:

- **Time-series range scans**: `ix_metrics_server_ts (server_id, timestamp)` and `ix_proc_server_ts (server_id, timestamp)` support index-only/range scans for `/metrics/history`, `/metrics/aggregate`, and latest process snapshot lookups.
- **Idempotent ingestion**: `uq_metrics_event_id (event_id)` enables `INSERT ... ON CONFLICT DO NOTHING` (`postgresql` / `sqlite`) so agent retries never create duplicate telemetry rows.
- **Incident grouping & filtering**: `ix_incidents_org_status_detected (organization_id, status, detected_at)` accelerates active incident dashboards; `ix_incidents_fingerprint (fingerprint)` speeds up cooldown checks.
- **Log correlation**: `ix_logs_server_ts (server_id, timestamp)`, `ix_logs_severity_ts (severity, timestamp)`, and `ix_logs_signature (event_signature)` accelerate warning/error correlation around incident detection windows.
- **Tenant & document deduplication**: `uq_server_org_machine (organization_id, machine_id)` and `uq_doc_org_hash (organization_id, content_hash)` enforce per-organization uniqueness.
