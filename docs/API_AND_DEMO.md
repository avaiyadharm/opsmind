# API Reference & Demonstration Walkthrough

## 1. REST API Summary (`/api/v1`)

Interactive OpenAPI documentation is served automatically at `/docs` (Swagger UI) and `/redoc` when the backend is running.

### Authentication & Organizations
- `POST /api/v1/auth/register` — Create user + organization (`admin` role for primary org)
- `POST /api/v1/auth/login` — Issue JWT access token + HttpOnly rotated refresh cookie
- `POST /api/v1/auth/refresh` — Rotate refresh token (reuse of revoked token revokes entire family)
- `POST /api/v1/auth/logout` — Revoke refresh token and clear cookie
- `GET /api/v1/auth/me` — Current user, organization, and effective role
- `GET /api/v1/auth/organizations` — Organizations the caller belongs to

### Agents & Servers
- `POST /api/v1/agents/register` — Enroll host/simulated agent via enrollment key -> returns `agent_id`, `token`, `server_id`
- `POST /api/v1/agents/heartbeat` — Agent liveness & outbox queue stats (`Authorization: Agent <id>:<token>`)
- `GET /api/v1/agents`, `GET /api/v1/agents/{id}`, `POST /api/v1/agents/{id}/revoke`, `POST /api/v1/agents/enrollment-key`
- `GET /api/v1/servers`, `GET /api/v1/servers/{id}`, `PATCH /api/v1/servers/{id}`
- `GET /api/v1/servers/{id}/processes`, `GET /api/v1/servers/{id}/health`

### Telemetry & Logs
- `POST /api/v1/metrics/ingest`, `POST /api/v1/metrics/batch` — Idempotent ingestion (`event_id` deduplication)
- `GET /api/v1/metrics`, `GET /api/v1/metrics/latest`, `GET /api/v1/metrics/history`, `GET /api/v1/metrics/aggregate`
- `POST /api/v1/logs/ingest` — Parse JSON/plain logs, redact secrets, collapse duplicate signatures
- `GET /api/v1/logs`, `GET /api/v1/logs/search`

### Incidents, Knowledge Base & AI/ML
- `GET /api/v1/incidents`, `GET /api/v1/incidents/{id}`, `GET /api/v1/incidents/{id}/timeline`
- `POST /api/v1/incidents/{id}/acknowledge`, `POST /api/v1/incidents/{id}/status`, `POST /api/v1/incidents/{id}/assign`
- `POST /api/v1/incidents/{id}/resolve` (optionally indexes resolution into Knowledge Base)
- `POST /api/v1/incidents/{id}/diagnose` — On-demand structured diagnosis
- `POST /api/v1/knowledge/documents`, `GET /api/v1/knowledge/documents`, `DELETE /api/v1/knowledge/documents/{id}`, `POST /api/v1/knowledge/search`
- `POST /api/v1/ai/chat` (supports NDJSON streaming), `POST /api/v1/ai/diagnose`, `GET /api/v1/ai/status`
- `GET /api/v1/ml/models`, `POST /api/v1/ml/train`, `POST /api/v1/ml/models/activate`, `GET /api/v1/ml/evaluation`, `GET /api/v1/ml/forecasts`
- `GET /api/v1/dashboard/summary`, `GET /api/v1/services/dependencies`, `POST /api/v1/services/nodes`, `POST /api/v1/services/edges`, `DELETE /api/v1/services/nodes/{id}`
- `GET/POST/PUT/DELETE /api/v1/alert-rules`, `GET/POST /api/v1/users`, `PUT /api/v1/users/{id}/role`, `GET /api/v1/settings`, `GET /api/v1/audit-logs`, `GET /api/v1/system/queue`

### Health & Observability
- `GET /health` — Liveness probe
- `GET /ready` — Dependency readiness (DB + Queue required; LLM & Qdrant reported as optional)
- `GET /metrics` — Prometheus text exposition (`http_requests_total`, `ml_inference_seconds`, `diagnosis_seconds`, etc.)
- `GET /api/v1/system/metrics` — JSON snapshot including p95 route latency

## 2. WebSocket Protocol

Endpoints: `/ws/metrics`, `/ws/incidents`, `/ws/live`

1. Connect via WebSocket.
2. Send auth frame within 5 seconds:
   ```json
   {"type": "auth", "token": "<access_jwt>"}
   ```
3. Server responds with `{"type": "ready", "channels": [...]}`.
4. Optional subscription narrowing:
   ```json
   {"type": "subscribe", "channels": ["metrics", "incidents"], "servers": ["<server_id>"]}
   ```

## 3. Reproducible End-to-End Demo Walkthrough

1. **Seed the demo organization, users, servers, service graph, alert rules, and knowledge base**:
   ```bash
   .venv/bin/python scripts/seed.py
   ```
   Credentials are written to `.demo-credentials` (git-ignored, `chmod 600`).
2. **Start the backend** (in-process workers enabled in development):
   ```bash
   PYTHONPATH=backend:. .venv/bin/uvicorn app.main:create_app --factory --port 8000
   ```
3. **Start the frontend**:
   ```bash
   cd frontend && npm run dev
   ```
4. **Run simulated telemetry with real anomaly scenarios** (`web-01` CPU spike, `worker-01` memory leak, `cache-01` network surge & missing heartbeat, `db-01` disk exhaustion):
   ```bash
   .venv/bin/python scripts/simulate.py --backfill 15 --speed 6
   ```
5. **Optionally run the real host agent** alongside simulated servers:
   ```bash
   OPSMIND_AGENT_ENROLLMENT_KEY=$(python3 -c 'import json;print(json.load(open(".demo-credentials"))["enrollment_key"])') \
     .venv/bin/python -m agent.main
   ```
6. Open `http://localhost:3000`, sign in with `admin@opsmind.local` from `.demo-credentials`, and explore live metrics, anomaly-triggered incidents, evidence-checked AI diagnoses, the AI Assistant, Service Dependency Map, and ML Analytics.
