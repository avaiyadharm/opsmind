# Distributed-systems design

## Delivery guarantees
* **Agent → API: at-least-once.** Events stay in the agent's SQLite outbox until the API acknowledges them.
  Timeouts cause resends; `UNIQUE(event_id)` + `ON CONFLICT DO NOTHING` makes storage idempotent.
* **API → workers: at-least-once.** Redis tasks move to an in-flight ZSET with a visibility deadline when
  dequeued (`BZPOPMIN` is atomic). Crashed workers' tasks are re-queued by the reaper. Completed task keys are
  recorded in `task_records`, so redelivered `diagnose_incident`/`index_document` tasks are skipped;
  `analyze_metrics` is naturally idempotent (it rewrites the same scores and grouping absorbs repeats).
* We do **not** claim exactly-once processing.

## Prioritisation & starvation
Score = `priority × 60 + enqueue_time`. Critical incidents (0) are diagnosed before low ones (3), but any task
that has waited 60 s more than another is treated as one level more urgent.

## Named queues
`opsmind:q:<name>` sorted sets: `analyze:<shard>` (ML), `ai` (diagnosis, indexing), `default`. A worker passes
its queue list to `BZPOPMIN`, which pops atomically across several keys. Before this change every worker
popped every task and re-queued the kinds it could not handle, adding latency and Redis churn.

## Retries, DLQ, backpressure
Failures retry with exponential backoff + full jitter (max 3 attempts by default), then go to a capped
dead-letter list exposed in the UI. Each named queue is bounded; if one is full, ingestion keeps storing
telemetry and records the skipped analysis in a metric rather than failing the agent. These behaviours are
covered by integration tests against a real Redis (`tests/integration/test_redis_queue.py`).

## Notifications
Incident creation and escalation (at or above `OPSMIND_NOTIFY_MIN_SEVERITY`) are POSTed to
`OPSMIND_NOTIFY_WEBHOOK_URL` in a background task (never blocking the publisher), with retries + jitter, no
retry on 4xx, an optional HMAC-SHA256 signature (`X-OpsMind-Signature`), and only identifiers + summary in the
payload. Only the process that created the incident notifies (events bridged from Redis are skipped).

## Scaling
* API replicas are stateless (JWT auth, Redis-backed rate limits, Redis pub/sub for WebSocket fan-out).
* AI workers scale horizontally (`docker compose up --scale ai-worker=3`).
* **ML workers shard by server.** Analysis is stateful (per-server sliding windows and host baselines), so
  each server is pinned to one shard: `shard = crc32(server_id) mod OPSMIND_ANALYSIS_SHARDS` (crc32 is
  identical in every process, unlike Python's randomised `hash()`). Tasks go to the Redis queue
  `analyze:<shard>`; worker *i* runs `--shard i` and blocks only on that queue. AI work goes to the `ai` queue.
  Verified live with 2 shards: each worker processed only its own servers, every server was analysed.
  Changing the shard count moves servers between workers; a moved server's window is re-warmed from the DB
  (cold-start path) and its host baseline re-learned during the warm-up period.
* PostgreSQL: time-partitioned metrics (native partitioning or TimescaleDB) and read replicas for dashboards.

## Real-time delivery
Workers publish bus events to Redis pub/sub; each API replica forwards to its local WebSocket clients. Each
client has a bounded queue: slow consumers lose the oldest metrics frame (superseded anyway) and are
disconnected after sustained overflow, so one slow browser cannot stall the broadcaster.

## Graceful degradation matrix
See ARCHITECTURE.md §9.

## V2 delivery boundaries

PostgreSQL locks eligible analysis rows with `FOR UPDATE SKIP LOCKED`. SQLite obtains the writer lock before selecting its local relay batch. Failed publication backs off exponentially. The worker completes metric analysis, incident writes and checkpoint updates in the same database transaction. A crash before commit leaves the batch incomplete. The next valid delivery can retry it. Score and checkpoint writes roll back together. A crash after commit can cause a repeated delivery whose completion guard becomes a no-op. Five-minute Redis lease recovery is independent of the 15-minute database reconciliation window. Exhausted jobs record a terminal failure, allowing later batches to proceed.

Use one active ML consumer per analysis shard. Redis Lua transitions require a single Redis primary or compatible deployment. Redis Cluster support, automatic failover between different shard counts and diagnosis publication durability remain separate work.
