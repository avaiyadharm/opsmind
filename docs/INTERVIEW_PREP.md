# Technical interview preparation — OpsMind

Short, defensible answers. Each points to the code that implements it.

**Why FastAPI?** Async I/O (thousands of idle agent/WebSocket connections on one event loop), Pydantic
validation at the boundary, dependency injection for auth/DB/RBAC, automatic OpenAPI. CPU-bound work is pushed
to threads/worker processes so the loop stays responsive (`asyncio.to_thread`, `app/workers`).

**Why PostgreSQL, Redis and Qdrant?** PostgreSQL = durable, transactional, relational truth (incidents with
evidence must commit atomically; tenancy via foreign keys and scoped queries). Redis = fast ephemeral
coordination: priority queue (sorted set), in-flight tracking, DLQ, rate-limit counters, pub/sub. Qdrant =
approximate nearest-neighbour search over embeddings with payload filtering (tenant isolation). Qdrant is
rebuildable from chunk text stored in PostgreSQL.

**How does the agent collect OS metrics?** On Linux it reads `/proc/stat` twice and computes CPU% from jiffy
deltas; `/proc/meminfo` gives `MemAvailable`; `/proc/loadavg` the run-queue average. Network/disk throughput =
counter delta ÷ time delta, discarding negative deltas (counter reset). psutil provides the same on macOS.

**Multithreading vs multiprocessing?** Collectors are I/O-bound syscalls → threads (GIL released). ML scoring
and LLM calls are CPU/latency heavy → separate worker *processes* (ml-worker, ai-worker) communicating via Redis.

**Producer–consumer?** Collector thread produces events into a bounded `queue.Queue`; sender thread consumes
into a SQLite outbox and ships batches. Bounded queue = bounded memory; when full the producer spills to disk.

**Race conditions?** Locks around shared state (outbox, rate tables), `INSERT OR IGNORE`/`ON CONFLICT` for
idempotency, atomic Redis primitives (`BZPOPMIN`, `ZREM` as claim), and serialising the stateful analysis task.

**Isolation Forest?** Builds random trees with random split features/values. Anomalies are few and different,
so they get isolated near the root: shorter average path length → higher anomaly score. Linear-ish training,
no distance computations, no labels. We tune the decision threshold on validation data — the contamination
parameter is a modelling assumption, not a measured anomaly rate.

**Autoencoders?** Encoder compresses 20 features to a 6-d latent; decoder reconstructs. Trained only on normal
data, it reconstructs normal patterns well; unusual combinations reconstruct badly → high MSE = anomaly score.
Early stopping on validation loss; best checkpoint restored.

**LSTM forecasting?** Recurrent network with gated memory over sliding windows (36 past points → 6 future).
Scaled with training-split statistics only; inverse-transformed for MAE/RMSE. It did not beat persistence, so
production uses a baseline — knowing *when not to use* deep learning is the point.

**Embeddings?** A transformer (MiniLM-L6) maps text to a 384-d vector, mean-pooled and L2-normalised, so cosine
similarity ≈ semantic similarity.

**Vector search?** Qdrant uses HNSW, a layered proximity graph navigated greedily: sub-linear approximate k-NN,
with payload filters (organisation) applied during search.

**BM25?** Term-frequency with saturation (k1) and document-length normalisation (b), weighted by IDF. Great for
exact identifiers like `ECONNREFUSED`, which embeddings may blur.

**Hybrid retrieval?** Run both, fuse ranks with Reciprocal Rank Fusion (Σ 1/(60+rank)) — no score calibration
needed. Optional cross-encoder rerank of the top candidates (better ordering, ~40× slower here).

**How does RAG reduce unsupported generation?** The model only sees evidence blocks with ids; the prompt
requires citing ids and stating uncertainty; the verifier strips unknown ids, downgrades unsupported or
single-evidence-type claims, flags names not present in evidence, and triggers one bounded retry. If the LLM is
unavailable or emits invalid JSON, a deterministic evidence-only report is used.

**Incident correlation?** Confirmed anomaly → look for an active incident on the server within 10 minutes →
merge (occurrences, contributors, possible severity escalation) or create with evidence snapshot: metrics
summary, nearest process snapshot, warning+ log signatures in −10/+2 min, BFS blast radius in the dependency
graph, similar past incidents (Jaccard on affected metrics + same server + has resolution).

**WebSockets?** One authenticated socket per tab (token sent as first message, not in the URL). Server keeps
per-client bounded queues; REST loads history, WS streams increments; reconnection uses capped backoff + jitter.

**Indexing?** Composite `(server_id, timestamp)` turns "last hour of server X" into an index range scan instead
of a table scan; unique `event_id` enforces idempotency in the database itself.

**Failure handling?** Offline buffering, retries with jitter, visibility timeouts + reaper, DLQ, circuit breaker,
BM25 fallback, backpressure that preserves telemetry, heartbeat-based offline detection. See ARCHITECTURE §9.

**Horizontal scaling?** Stateless API replicas behind a load balancer; Redis pub/sub for WS fan-out; scale AI
workers freely; shard ML workers by server hash; partition metrics by time; read replicas for dashboards.

**Security & isolation?** Argon2id, short JWTs, rotating refresh tokens with reuse detection, RBAC, org-scoped
queries returning 404 cross-tenant, hashed agent tokens, redaction, upload validation, prompt-injection defences.

**What would you do next?** TimescaleDB/partitioning, ML worker sharding, an LLM-judge groundedness eval,
OpenTelemetry tracing, Kubernetes manifests, real labelled incident data.
