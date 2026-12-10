import uuid
from datetime import UTC, datetime, timedelta

from backend.tests.helpers import auth, register_agent, register_and_login


def event(ts=None, cpu=20.0, **kw):
    return {"event_id": uuid.uuid4().hex, "timestamp": (ts or datetime.now(UTC)).isoformat(), "cpu_usage": cpu,
            "memory_usage": 40.0, "disk_usage": 55.0, "network_sent_rate": 1e5, "network_recv_rate": 2e5,
            "load_avg_1": 1.0, "process_count": 300, **kw}


async def test_agent_register_and_idempotent_batch(app_ctx):
    _, client = app_ctx
    tokens = await register_and_login(client)
    reg, agent_h = await register_agent(client)
    evs = [event(), event()]
    r = await client.post("/api/v1/metrics/batch", json={"events": evs}, headers=agent_h)
    assert r.status_code == 200 and r.json()["accepted"] == 2
    r = await client.post("/api/v1/metrics/batch", json={"events": evs}, headers=agent_h)  # retransmission
    assert r.json() == {"accepted": 0, "duplicates": 2, "event_ids": [e["event_id"] for e in evs]}
    page = (await client.get(f"/api/v1/metrics?server_id={reg['server_id']}", headers=auth(tokens))).json()
    assert page["total"] == 2
    servers = (await client.get("/api/v1/servers", headers=auth(tokens))).json()
    assert servers["items"][0]["status"] == "online" and servers["items"][0]["latest"]["cpu"] == 20.0


async def test_invalid_agent_token_and_enrollment(app_ctx):
    _, client = app_ctx
    await register_and_login(client)
    reg, _ = await register_agent(client)
    bad = {"Authorization": f"Agent {reg['agent_id']}:wrong"}
    assert (await client.post("/api/v1/metrics/batch", json={"events": [event()]}, headers=bad)).status_code == 401
    r = await client.post("/api/v1/agents/register", json={"enrollment_key": "nope-nope-nope", "hostname": "x",
                                                           "machine_id": "machine-9999"})
    assert r.status_code == 401


async def test_validation_and_oversized_payload(app_ctx):
    _, client = app_ctx
    await register_and_login(client)
    _, agent_h = await register_agent(client)
    r = await client.post("/api/v1/metrics/batch", json={"events": [event(cpu=150)]}, headers=agent_h)
    assert r.status_code == 422 and r.json()["error"]["code"] == "validation_error"
    future = datetime.now(UTC) + timedelta(hours=2)
    assert (await client.post("/api/v1/metrics/batch", json={"events": [event(ts=future)]}, headers=agent_h)).status_code == 422
    huge = {"events": [event(details={"blob": "x" * 3_000_000})]}
    assert (await client.post("/api/v1/metrics/batch", json=huge, headers=agent_h)).status_code == 413


async def test_cross_org_isolation(app_ctx):
    _, client = app_ctx
    a = await register_and_login(client, "a@example.com", "Org A")
    reg, agent_h = await register_agent(client)  # global dev key -> first org (Org A)
    await client.post("/api/v1/metrics/batch", json={"events": [event()]}, headers=agent_h)
    b = await register_and_login(client, "b@example.com", "Org B")
    assert (await client.get("/api/v1/servers", headers=auth(b))).json()["total"] == 0
    assert (await client.get(f"/api/v1/servers/{reg['server_id']}", headers=auth(b))).status_code == 404
    assert (await client.get(f"/api/v1/metrics/history?server_id={reg['server_id']}", headers=auth(b))).status_code == 404
    assert (await client.get(f"/api/v1/servers/{reg['server_id']}", headers=auth(a))).status_code == 200


async def test_logs_parse_redact_and_search(app_ctx):
    _, client = app_ctx
    tokens = await register_and_login(client)
    _, agent_h = await register_agent(client)
    lines = [{"source": "app.log", "message": "2026-01-01T10:00:00Z ERROR db timeout after 3000ms password=hunter2"},
             {"source": "app.log", "message": "2026-01-01T10:00:01Z ERROR db timeout after 3100ms password=hunter3"},
             {"source": "app.log", "message": '{"level":"warning","message":"slow request","token":"abc"}'}]
    r = await client.post("/api/v1/logs/ingest", json={"lines": lines}, headers=agent_h)
    assert r.json() == {"accepted": 3, "stored": 2}  # two ERROR lines collapse into one signature
    page = (await client.get("/api/v1/logs/search?q=timeout", headers=auth(tokens))).json()
    assert page["total"] == 1
    item = page["items"][0]
    assert item["severity"] == "ERROR" and item["occurrences"] == 2
    assert "hunter" not in item["message"] and "[REDACTED]" in item["message"]


async def test_history_aggregation(app_ctx):
    _, client = app_ctx
    tokens = await register_and_login(client)
    reg, agent_h = await register_agent(client)
    now = datetime.now(UTC)
    evs = [event(ts=now - timedelta(seconds=5 * i), cpu=float(i)) for i in range(24)]
    await client.post("/api/v1/metrics/batch", json={"events": evs}, headers=agent_h)
    h = (await client.get(f"/api/v1/metrics/history?server_id={reg['server_id']}&minutes=10&bucket=60",
                          headers=auth(tokens))).json()
    assert h["bucket_seconds"] == 60 and 2 <= len(h["points"]) <= 4
    assert all(p["cpu"] is not None for p in h["points"])
