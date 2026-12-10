# API overview

Interactive OpenAPI docs: `http://localhost:8000/docs` (generated from the code). Prefix: `/api/v1`.
Auth: `Authorization: Bearer <access JWT>` for users; `Authorization: Agent <agent_id>:<token>` for agents.
Errors: `{"error": {"code", "message", "details", "request_id"}}`.

| Area | Endpoints |
|---|---|
| Auth | `POST /auth/register` · `POST /auth/login` · `POST /auth/refresh` (cookie or body) · `POST /auth/logout` · `GET /auth/me` · `GET /auth/organizations` |
| Agents | `POST /agents/register` (enrollment key) · `POST /agents/heartbeat` (agent) · `GET /agents` · `GET /agents/{id}` · `POST /agents/{id}/revoke` (admin) · `POST /agents/enrollment-key` (admin) |
| Servers | `GET /servers` (search, status, sort, paging) · `GET /servers/{id}` · `PATCH /servers/{id}` (admin) · `GET /servers/{id}/processes` · `GET /servers/{id}/health` |
| Metrics | `POST /metrics/ingest` · `POST /metrics/batch` (agent, idempotent) · `GET /metrics` · `GET /metrics/latest` · `GET /metrics/history` (auto-bucketed) · `GET /metrics/aggregate` |
| Logs | `POST /logs/ingest` (agent) · `GET /logs` · `GET /logs/search` · `GET /logs/signatures` |
| Incidents | `GET /incidents` · `GET /incidents/{id}` · `GET /incidents/{id}/timeline` · `POST /incidents/{id}/acknowledge` · `POST /incidents/{id}/status` · `POST /incidents/{id}/assign` · `POST /incidents/{id}/resolve` · `POST /incidents/{id}/diagnose` (operator) |
| Knowledge | `POST /knowledge/documents` (multipart) · `GET /knowledge/documents` · `GET /knowledge/documents/{id}` · `GET …/{id}/chunks` · `POST …/{id}/reindex` · `DELETE …/{id}` · `POST /knowledge/search` |
| AI | `POST /ai/chat` (optional NDJSON streaming) · `POST /ai/diagnose` · `GET /ai/status` |
| ML | `GET /ml/models` · `POST /ml/train` (admin) · `POST /ml/models/activate` (admin, rollback) · `GET /ml/evaluation` · `GET /ml/forecasts` |
| Dashboard / services | `GET /dashboard/summary` · `GET /services/dependencies` · `POST /services/nodes` · `POST /services/edges` (cycle-checked) · `DELETE /services/nodes/{id}` |
| Admin | `GET/POST/PUT/DELETE /alert-rules` · `GET/POST /users` · `PUT /users/{id}/role` · `GET /settings` · `GET /audit-logs` · `GET /system/queue` |
| Health | `GET /health` (liveness) · `GET /ready` (dependencies) · `GET /metrics` (Prometheus) · `GET /api/v1/system/metrics` |
| WebSocket | `/ws/metrics`, `/ws/incidents`, `/ws/live` — send `{"type":"auth","token":…}` first, then optional `{"type":"subscribe","channels":[…],"servers":[…]}` |
