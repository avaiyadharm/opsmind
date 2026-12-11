"""Integration tests for workers (retries/DLQ/idempotency), admin RBAC, ML routes, and observability."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from app.workers.queue import Task
from app.workers.runner import WorkerPool

from backend.tests.helpers import auth, drain, register_agent, register_and_login


async def test_worker_retry_dead_letter_and_idempotency(app_ctx):
    app, client = app_ctx
    h = auth(await register_and_login(client))
    c = app.state.container
    c.settings.task_max_retries = 0  # fail straight to DLQ for fast deterministic test

    # Unknown task kind -> dead-letter immediately
    await c.queue.enqueue(Task("unknown_kind", {}, key="bad-1"))
    pool = WorkerPool(c, 1)
    t = await c.queue.dequeue(timeout=0.05)
    assert t is not None
    await pool.handle(t)
    assert (await c.queue.stats())["dead"] == 1

    # Handler exception -> retries exhausted -> dead-letter + recorded in TaskRecord
    await c.queue.enqueue(Task("diagnose_incident", {"incident_id": "missing-id"}, key="fail-diag-1"))
    t2 = await c.queue.dequeue(timeout=0.05)
    assert t2 is not None
    await pool.handle(t2)
    q_status = (await client.get("/api/v1/system/queue", headers=h)).json()
    assert (await c.queue.stats())["dead"] == 2
    assert q_status["stats"]["dead"] == 0 and q_status["dead_letters"] == []

    # Duplicate already-done task key -> skipped idempotently
    await pool._record(Task("index_document", {}, key="done-doc-1"), "done")
    await c.queue.enqueue(Task("index_document", {"document_id": "nonexistent"}, key="done-doc-1"))
    t3 = await c.queue.dequeue(timeout=0.05)
    assert t3 is not None
    await pool.handle(t3)  # would raise NotFound if not skipped


async def test_admin_routes_ml_endpoints_and_observability(app_ctx):
    app, client = app_ctx
    h = auth(await register_and_login(client))

    # Alert rule CRUD
    r = await client.post(
        "/api/v1/alert-rules",
        headers=h,
        json={"name": "High Mem", "metric": "memory_usage", "condition": ">=", "threshold": 90, "severity": "high"},
    )
    assert r.status_code == 201
    rid = r.json()["id"]
    assert len((await client.get("/api/v1/alert-rules", headers=h)).json()) == 1
    assert (
        await client.put(
            f"/api/v1/alert-rules/{rid}",
            headers=h,
            json={"name": "High Mem 95", "metric": "memory_usage", "condition": ">=", "threshold": 95, "severity": "critical"},
        )
    ).status_code == 200
    assert (await client.delete(f"/api/v1/alert-rules/{rid}", headers=h)).status_code == 204

    # User management & last-admin guard
    u = await client.post(
        "/api/v1/users",
        headers=h,
        json={"name": "Op", "email": "op@example.com", "password": "operatorpass123", "role": "operator"},
    )
    assert u.status_code == 201
    uid = u.json()["id"]
    assert (await client.put(f"/api/v1/users/{uid}/role", headers=h, json={"role": "viewer"})).status_code == 200
    me_id = (await client.get("/api/v1/auth/me", headers=h)).json()["user"]["id"]
    assert (await client.put(f"/api/v1/users/{me_id}/role", headers=h, json={"role": "viewer"})).status_code == 409

    orgs = (await client.get("/api/v1/auth/organizations", headers=h)).json()
    assert len(orgs) == 1 and orgs[0]["current"] is True

    # Enrollment key rotation, settings, audit logs
    rot = await client.post("/api/v1/agents/enrollment-key", headers=h)
    assert rot.status_code == 200 and rot.json()["enrollment_key"].startswith("enr_")
    settings_out = (await client.get("/api/v1/settings", headers=h)).json()
    assert settings_out["organization"]["has_enrollment_key"] is True
    audits = (await client.get("/api/v1/audit-logs", headers=h)).json()
    assert len(audits) >= 3

    # ML endpoints & forecasts
    reg, agent_h = await register_agent(client, key=rot.json()["enrollment_key"])
    now = datetime.now(UTC) - timedelta(minutes=2)
    evs = [
        {
            "event_id": uuid.uuid4().hex,
            "timestamp": (now + timedelta(seconds=5 * i)).isoformat(),
            "cpu_usage": 25.0 + i * 0.5,
            "memory_usage": 45.0,
            "disk_usage": 50.0,
        }
        for i in range(16)
    ]
    assert (await client.post("/api/v1/metrics/batch", json={"events": evs}, headers=agent_h)).status_code == 200
    assert (
        await client.post(
            "/api/v1/metrics/ingest",
            json={"event_id": uuid.uuid4().hex, "timestamp": datetime.now(UTC).isoformat(), "cpu_usage": 33.0},
            headers=agent_h,
        )
    ).status_code == 200
    await drain(app)
    assert (await client.patch(f"/api/v1/servers/{reg['server_id']}", headers=h, json={"importance": 3})).status_code == 200
    agg = (await client.get(f"/api/v1/metrics/aggregate?server_id={reg['server_id']}&minutes=10", headers=h)).json()
    assert "points" in agg
    fc = (await client.get(f"/api/v1/ml/forecasts?server_id={reg['server_id']}&metric=cpu_usage", headers=h)).json()
    assert fc["method"] == "damped_trend_baseline" and len(fc["points"]) == 12
    assert (await client.get("/api/v1/ml/models", headers=h)).status_code == 200
    assert (await client.get("/api/v1/ml/evaluation", headers=h)).status_code == 200

    # Observability endpoints
    prom = await client.get("/metrics")
    assert prom.status_code == 200 and "http_requests_total" in prom.text
    sys_m = await client.get("/api/v1/system/metrics")
    assert sys_m.status_code == 200 and "latency_p95_s" in sys_m.json()
