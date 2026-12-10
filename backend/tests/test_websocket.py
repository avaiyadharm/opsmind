import uuid
from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient


@pytest.fixture()
def sync_app(tmp_path, monkeypatch):
    monkeypatch.setenv("OPSMIND_ENV", "test")
    from backend.tests.conftest import database_url

    monkeypatch.setenv("OPSMIND_DATABASE_URL", database_url(tmp_path))
    monkeypatch.setenv("OPSMIND_JWT_SECRET", "test-secret-" + "y" * 40)
    monkeypatch.setenv("OPSMIND_AGENT_ENROLLMENT_KEY", "test-enrollment-key")
    monkeypatch.setenv("OPSMIND_MODEL_DIR", str(tmp_path / "models"))
    monkeypatch.setenv("OPSMIND_RUN_WORKERS_INPROCESS", "false")
    from app.core.config import get_settings

    get_settings.cache_clear()
    from app.main import create_app

    with TestClient(create_app(get_settings())) as c:
        yield c
    get_settings.cache_clear()


def test_ws_requires_auth_and_streams_metrics(sync_app):
    c = sync_app
    with c.websocket_connect("/ws/metrics") as ws:
        ws.send_json({"type": "auth", "token": "invalid"})
        with pytest.raises(Exception):
            ws.receive_json()
    c.post("/api/v1/auth/register", json={"name": "A", "email": "a@x.io", "password": "supersecret123", "organization_name": "A"})
    tok = c.post("/api/v1/auth/login", json={"email": "a@x.io", "password": "supersecret123"}).json()["access_token"]
    reg = c.post("/api/v1/agents/register", json={"enrollment_key": "test-enrollment-key", "hostname": "h1",
                                                   "machine_id": "machine-ws-1"}).json()
    with c.websocket_connect("/ws/metrics") as ws:
        ws.send_json({"type": "auth", "token": tok})
        assert ws.receive_json()["type"] == "ready"
        ev = {"event_id": uuid.uuid4().hex, "timestamp": datetime.now(UTC).isoformat(), "cpu_usage": 12.5}
        r = c.post("/api/v1/metrics/batch", json={"events": [ev]},
                   headers={"Authorization": f"Agent {reg['agent_id']}:{reg['token']}"})
        assert r.status_code == 200
        msg = ws.receive_json()
        while msg["type"] != "metrics.ingested":
            msg = ws.receive_json()
        assert msg["data"]["points"][0]["cpu"] == 12.5
