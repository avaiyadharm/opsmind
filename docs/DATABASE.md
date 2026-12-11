# Database design

PostgreSQL is the system of record (relational integrity, transactions, rich queries). Redis holds ephemeral
coordination state (queue, rate limits, pub/sub). Qdrant holds embeddings only — chunk text stays relational.

## ER diagram

```mermaid
erDiagram
  organizations ||--o{ organization_memberships : has
  users ||--o{ organization_memberships : belongs
  users ||--o{ refresh_tokens : owns
  organizations ||--o{ servers : owns
  servers ||--o{ agents : "reported by"
  servers ||--o{ metrics : emits
  servers ||--o{ process_snapshots : emits
  servers ||--o{ logs : emits
  organizations ||--o{ incidents : has
  servers ||--o{ incidents : affects
  users ||--o{ incidents : "assigned"
  incidents ||--o{ incident_evidence : has
  incidents ||--o{ incident_events : timeline
  incidents ||--o{ ai_diagnoses : has
  organizations ||--o{ knowledge_documents : owns
  knowledge_documents ||--o{ knowledge_chunks : split
  organizations ||--o{ alert_rules : defines
  organizations ||--o{ service_nodes : declares
  service_nodes ||--o{ service_dependencies : "source/target"
  organizations ||--o{ audit_logs : records
  metrics {
    bigint id PK
    text server_id FK
    text event_id UK
    timestamptz timestamp
    float cpu_usage
    float memory_usage
    float disk_usage
    float network_sent
    float network_received
    float load_average
    float anomaly_score
    jsonb additional_metrics
  }
  incidents {
    text id PK
    text organization_id FK
    text server_id FK
    text severity
    text status
    text fingerprint
    timestamptz detected_at
    timestamptz last_seen_at
  }
```

Additional tables: `ml_models` (registry mirror), `task_records` (idempotency ledger for background tasks).

## Indexing strategy

| Index | Query it serves | Why |
|---|---|---|
| `metrics(server_id, timestamp)` | history, aggregation, evidence windows | Composite B-tree: equality on server, range on time → index range scan |
| `UNIQUE metrics(event_id)` | idempotent ingestion | Duplicate batches rejected by the DB, race-safe |
| `logs(server_id, timestamp)`, `logs(event_signature)`, `logs(severity, timestamp)` | log explorer, correlation | Filter + sort without full scans |
| `incidents(organization_id, status, detected_at)` | incident list, dashboard | Tenant-scoped status filter, newest first |
| `incidents(fingerprint)` | grouping / cooldown / recurrence | Point lookups during detection |
| `UNIQUE knowledge_documents(organization_id, content_hash)` | dedupe | Same file uploaded twice is rejected |
| `UNIQUE servers(organization_id, machine_id)` | agent re-registration | Same machine maps to the same server |

## Other decisions

* **Timezone-aware UTC** everywhere (`UTCDateTime` type normalises on write, re-attaches UTC on SQLite reads).
* **JSONB** for semi-structured details (per-core CPU, partitions) keeps the hot columns narrow.
* **Time buckets**: `floor(extract(epoch from ts)/b)*b` (PostgreSQL) — equivalent to TimescaleDB `time_bucket`.
  `/metrics/history` picks a bucket so responses stay ≤ ~400 points.
* **Retention**: hourly job deletes metrics > 14 d, logs > 7 d, process snapshots > 2 d (configurable).
* **Transactions**: incident + evidence + first timeline entry commit atomically.
* **Pooling**: asyncpg pool (`pool_size`, `max_overflow`, `pool_pre_ping`, recycle 30 min).
* **Migrations**: Alembic (`backend/migrations`); deterministic constraint naming convention.
* **TimescaleDB (optional, not enabled)**: hypertables require unique indexes to include the partition column,
  so `UNIQUE(event_id)` would become `UNIQUE(event_id, timestamp)`; documented as future work.

## V2 schema changes

`0004` scopes the telemetry event uniqueness constraint to `(server_id, event_id)` and adds `analysis_outbox`. `0005` adds the per-server JSON checkpoint. `0006` records terminal analysis failure. `0007` adds optional W3C trace context. Migration `0008` adds partial indexes for active batches and timestamp indexes for pruning. Completed and failed outbox rows expire with the telemetry retention window. The server foreign keys cascade on server deletion. Upgrade with API and workers stopped because the ingester and queue transition formats changed together.
