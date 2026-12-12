"""End-to-end through the real pipeline: ingest -> ML -> incident -> RAG -> diagnosis -> resolve -> KB."""

import uuid
from datetime import UTC, datetime, timedelta

from backend.tests.helpers import auth, drain, register_agent, register_and_login

RUNBOOK = b"""# Runbook: High CPU Utilization
## Symptoms
CPU usage above 85 percent and load average above core count.
## Investigation steps
Identify the top processes by CPU with top. Check for runaway busy loops and retry storms.
"""


def ev(ts, cpu, procs=None, logs=None):
    return {"event_id": uuid.uuid4().hex, "timestamp": ts.isoformat(), "cpu_usage": cpu, "memory_usage": 41.0,
            "disk_usage": 55.0, "network_sent_rate": 1e5, "network_recv_rate": 2e5, "load_avg_1": cpu / 12,
            "process_count": 300, "processes": procs or [], "logs": logs or []}


async def test_cpu_spike_creates_incident_and_diagnosis(app_ctx):
    app, client = app_ctx
    tokens = await register_and_login(client)
    h = auth(tokens)
    r = await client.post("/api/v1/knowledge/documents", headers=h, files={"file": ("high-cpu.md", RUNBOOK, "text/markdown")},
                          data={"document_type": "runbook"})
    assert r.status_code == 201, r.text
    reg, agent_h = await register_agent(client)
    await drain(app)
    doc = (await client.get("/api/v1/knowledge/documents", headers=h)).json()["items"][0]
    assert doc["processing_status"] == "indexed" and doc["chunk_count"] >= 1

    now = datetime.now(UTC) - timedelta(minutes=10)
    normal = [ev(now + timedelta(seconds=5 * i), 20 + (i % 5)) for i in range(80)]
    hot_proc = [{"pid": 4242, "ppid": 1, "name": "node", "status": "running", "cpu_percent": 97.0, "memory_percent": 3.0,
                 "num_threads": 12}]
    spike = [ev(now + timedelta(seconds=5 * (80 + i)), 97.0, hot_proc,
                [{"source": "app.log", "message": "ERROR upstream request timeout, retrying"}]) for i in range(8)]
    for chunk in (normal[:40], normal[40:], spike):
        assert (await client.post("/api/v1/metrics/batch", json={"events": chunk}, headers=agent_h)).status_code == 200
        await drain(app)

    incs = (await client.get("/api/v1/incidents", headers=h)).json()
    assert incs["total"] == 1, incs  # grouped: one incident, not one per anomalous sample
    inc = incs["items"][0]
    assert "cpu" in {m["metric"] for m in inc["affected_metrics"]}
    assert inc["occurrence_count"] >= 2

    detail = (await client.get(f"/api/v1/incidents/{inc['id']}", headers=h)).json()
    assert {e["evidence_type"] for e in detail["evidence"]} >= {"metric", "process", "log"}
    assert detail["diagnoses"], "automatic diagnosis should have run in the worker"
    d = detail["diagnoses"][0]
    assert d["model_name"] == "deterministic-rules"
    report = d["report"]
    assert report["requires_human_review"] is True
    causes = report["potential_root_causes"]
    assert any("node" in c["cause"] for c in causes)
    ev_ids = {e["id"] for e in d["evidence"]}
    assert all(set(c["supporting_evidence"]) <= ev_ids for c in causes)  # verified: no fabricated references
    assert any(e["kind"] == "document" for e in d["evidence"]), "RAG should retrieve the runbook"

    tl = (await client.get(f"/api/v1/incidents/{inc['id']}/timeline", headers=h)).json()
    assert tl[0]["kind"] == "detected"
    assert (await client.post(f"/api/v1/incidents/{inc['id']}/acknowledge", headers=h)).json()["status"] == "acknowledged"
    r = await client.post(f"/api/v1/incidents/{inc['id']}/resolve", headers=h,
                          json={"resolution_notes": "Rolled back release with regex backtracking bug", "add_to_knowledge_base": True})
    assert r.json()["status"] == "resolved"
    assert (await client.post(f"/api/v1/incidents/{inc['id']}/status", headers=h, json={"status": "investigating"})).status_code == 409
    await drain(app)
    docs = (await client.get("/api/v1/knowledge/documents?document_type=incident_report", headers=h)).json()
    assert docs["total"] == 1 and docs["items"][0]["processing_status"] == "indexed"
    res = (await client.post("/api/v1/knowledge/search", headers=h, json={"query": "regex backtracking rollback"})).json()
    assert res["hits"][0]["document_id"] == docs["items"][0]["id"]


async def test_alert_rule_and_dashboard(app_ctx):
    app, client = app_ctx
    tokens = await register_and_login(client)
    h = auth(tokens)
    r = await client.post("/api/v1/alert-rules", headers=h, json={"name": "Disk almost full", "metric": "disk_usage",
                                                                   "condition": ">=", "threshold": 95, "severity": "high"})
    assert r.status_code == 201
    _, agent_h = await register_agent(client)
    now = datetime.now(UTC) - timedelta(minutes=3)
    evs = [ev(now + timedelta(seconds=5 * i), 20) for i in range(15)]
    evs[-1]["disk_usage"] = 97.0
    await client.post("/api/v1/metrics/batch", json={"events": evs}, headers=agent_h)
    await drain(app)
    incs = (await client.get("/api/v1/incidents", headers=h)).json()["items"]
    assert any(i["title"].startswith("Disk almost full") and i["severity"] == "high" for i in incs)
    s = (await client.get("/api/v1/dashboard/summary", headers=h)).json()
    assert s["servers"]["online"] == 1 and s["incidents"]["active"] >= 1


async def test_assistant_answers_from_evidence(app_ctx):
    app, client = app_ctx
    h = auth(await register_and_login(client))
    r = await client.post("/api/v1/ai/chat", headers=h, json={"message": "Which processes are consuming the most memory?"})
    assert r.status_code == 200
    body = r.json()
    assert body["model_name"] == "deterministic-rules"
    assert "Insufficient evidence" in body["answer"]  # nothing ingested yet: must not invent processes
    _, agent_h = await register_agent(client)
    procs = [{"pid": 7, "name": "postgres", "cpu_percent": 5.0, "memory_percent": 22.5, "num_threads": 9}]
    await client.post("/api/v1/metrics/batch", headers=agent_h,
                      json={"events": [ev(datetime.now(UTC), 30, procs)]})
    body = (await client.post("/api/v1/ai/chat", headers=h, json={"message": "Which processes use the most memory?"})).json()
    assert "postgres" in body["answer"] and "top_processes" in body["tools_used"]


async def test_service_graph_rejects_cycles(app_ctx):
    _, client = app_ctx
    h = auth(await register_and_login(client))
    ids = {}
    for name in ("api", "db", "cache"):
        ids[name] = (await client.post("/api/v1/services/nodes", headers=h, json={"name": name})).json()["id"]
    assert (await client.post("/api/v1/services/edges", headers=h, json={"source_id": ids["api"], "target_id": ids["db"]})).status_code == 201
    assert (await client.post("/api/v1/services/edges", headers=h, json={"source_id": ids["db"], "target_id": ids["cache"]})).status_code == 201
    r = await client.post("/api/v1/services/edges", headers=h, json={"source_id": ids["cache"], "target_id": ids["api"]})
    assert r.status_code == 400 and "cycle" in r.json()["error"]["message"]
    g = (await client.get("/api/v1/services/dependencies", headers=h)).json()
    assert g["startup_order"] == ["cache", "db", "api"] and g["cycle"] is None


async def test_ready_reports_degradation(app_ctx):
    _, client = app_ctx
    r = (await client.get("/ready")).json()
    assert r["status"] == "ready" and r["checks"]["llm"]["provider"] == "deterministic"


async def test_missing_heartbeat_marks_offline_and_opens_incident(app_ctx):
    from app.database.session import get_sessionmaker
    from app.models import Server
    from app.services.analysis_service import check_heartbeats

    app, client = app_ctx
    h = auth(await register_and_login(client))
    reg, _ = await register_agent(client)
    async with get_sessionmaker()() as s:
        srv = await s.get(Server, reg["server_id"])
        srv.last_seen = datetime.now(UTC) - timedelta(minutes=10)  # agent silent for 10 minutes
        srv.importance = 3
        await s.commit()
        assert await check_heartbeats(s, app.state.container) == 1
        assert await check_heartbeats(s, app.state.container) == 0  # already offline: not re-reported
    servers = (await client.get("/api/v1/servers", headers=h)).json()["items"]
    assert servers[0]["status"] == "offline"
    incs = (await client.get("/api/v1/incidents", headers=h)).json()["items"]
    assert len(incs) == 1 and incs[0]["title"].startswith("Missing heartbeat") and incs[0]["severity"] == "high"
    assert incs[0]["affected_metrics"][0]["metric"] == "telemetry_gap"


async def test_retention_deletes_only_expired_rows(app_ctx):
    from app.database.session import get_sessionmaker
    from app.models import LogEntry, Metric
    from app.services.analysis_service import apply_retention
    from sqlalchemy import func, select

    app, client = app_ctx
    await register_and_login(client)
    reg, agent_h = await register_agent(client)
    now = datetime.now(UTC)
    await client.post("/api/v1/metrics/batch", headers=agent_h, json={"events": [ev(now - timedelta(minutes=1), 20.0)]})
    async with get_sessionmaker()() as s:
        s.add(Metric(server_id=reg["server_id"], event_id=uuid.uuid4().hex, timestamp=now - timedelta(days=30), cpu_usage=1.0))
        s.add(LogEntry(server_id=reg["server_id"], timestamp=now - timedelta(days=30), severity="INFO", source="x",
                       message="old", event_signature="0" * 16))
        await s.commit()
        out = await apply_retention(s, app.state.container)
        assert out["metrics"] == 1 and out["logs"] == 1
        assert (await s.execute(select(func.count()).select_from(Metric))).scalar_one() == 1  # recent row kept


async def test_diagnosis_intent_deduplicates_republished_jobs(app_ctx):
    import asyncio

    from app.database.session import get_sessionmaker
    from app.models import AIDiagnosis, AIOutbox, Server
    from app.services.incident_service import record_anomaly
    from app.workers.outbox import dispatch_ai
    from app.workers.runner import WorkerPool
    from sqlalchemy import func, select

    app, client = app_ctx
    await register_and_login(client)
    agent, _ = await register_agent(client)
    c = app.state.container
    async with get_sessionmaker()() as session:
        server = await session.get(Server, agent["server_id"])
        incident = await record_anomaly(session, server, datetime.now(UTC), 0.9,
                                        [{"metric": "cpu", "deviation": 8.0}], "test")
        assert (await c.queue.stats())["queued"] == 0
        intent = (await session.scalars(select(AIOutbox).where(AIOutbox.resource_id == incident.id))).one()
        assert intent.kind == "diagnose_incident"
        assert await dispatch_ai(session, c) == 1
        intent.published_at = None
        await session.commit()
        assert await dispatch_ai(session, c) == 1
    first = await c.queue.dequeue()
    second = await c.queue.dequeue()
    pool = WorkerPool(c)
    await asyncio.gather(pool.handle(first), pool.handle(second))
    async with get_sessionmaker()() as session:
        assert (await session.scalar(select(func.count()).select_from(AIDiagnosis))) == 1


async def test_assistant_ranks_tenant_metrics_and_resolves_followup(app_ctx):
    _, client = app_ctx
    headers = auth(await register_and_login(client))
    for host, cpu in [("cool-host", 5), ("busy-host", 72)]:
        registered, agent_headers = await register_agent(client, machine_id=host, hostname=host)
        response = await client.post("/api/v1/metrics/batch", headers=agent_headers,
                                     json={"events": [ev(datetime.now(UTC), cpu)]})
        assert response.status_code == 200

    question = "Which server has the highest CPU usage?"
    response = await client.post("/api/v1/ai/chat", headers=headers, json={"message": question})
    assert response.status_code == 200
    assert "busy-host" in response.json()["answer"] and "72.0%" in response.json()["answer"]
    response = await client.post("/api/v1/ai/chat", headers=headers, json={"message": "What about that server's memory?",
                                 "history": [{"role": "user", "content": question}]})
    assert "busy-host" in response.json()["answer"] and "41.0%" in response.json()["answer"]

    other = auth(await register_and_login(client, email="other@example.com", org="Org B"))
    response = await client.post("/api/v1/ai/chat", headers=other, json={"message": question})
    assert response.json()["evidence"] == []
    response = await client.post("/api/v1/ai/chat", headers=other,
                                 json={"message": question, "server_id": registered["server_id"]})
    assert response.status_code == 404
