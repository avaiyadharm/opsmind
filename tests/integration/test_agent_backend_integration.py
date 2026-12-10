"""Integration test: real OS Monitor agent -> real HTTP (Uvicorn) -> FastAPI -> DB."""

from __future__ import annotations

import socket
import threading
import time
from contextlib import suppress

import pytest
import uvicorn

from agent.config import AgentConfig
from agent.monitor import Monitor
from agent.transport.client import BackendClient, FatalTransportError


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


@pytest.fixture()
def live_server(tmp_path, monkeypatch):
    monkeypatch.setenv("OPSMIND_ENV", "test")
    from backend.tests.conftest import database_url

    monkeypatch.setenv("OPSMIND_DATABASE_URL", database_url(tmp_path))
    monkeypatch.setenv("OPSMIND_JWT_SECRET", "live-test-secret-" + "z" * 40)
    monkeypatch.setenv("OPSMIND_AGENT_ENROLLMENT_KEY", "live-enroll-key")
    monkeypatch.setenv("OPSMIND_EMBEDDING_BACKEND", "hashing")
    monkeypatch.setenv("OPSMIND_QDRANT_PATH", ":memory:")
    monkeypatch.setenv("OPSMIND_LLM_PROVIDER", "deterministic")
    monkeypatch.setenv("OPSMIND_MODEL_DIR", str(tmp_path / "models"))
    monkeypatch.setenv("OPSMIND_RUN_WORKERS_INPROCESS", "false")
    from app.analysis_reset import reset_state
    from app.core.config import get_settings
    from app.main import create_app

    get_settings.cache_clear()
    reset_state()
    app = create_app(get_settings(), start_workers=False)
    port = _free_port()
    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()

    import httpx

    base = f"http://127.0.0.1:{port}"
    deadline = time.monotonic() + 15.0
    while time.monotonic() < deadline:
        with suppress(Exception):
            if httpx.get(f"{base}/health", timeout=1.0).status_code == 200:
                break
        time.sleep(0.1)
    else:
        server.should_exit = True
        raise RuntimeError("uvicorn server did not become ready")

    yield base
    server.should_exit = True
    thread.join(timeout=5)
    get_settings.cache_clear()


def test_real_agent_monitor_communicates_over_http(live_server, tmp_path):
    import httpx

    # 1. Provision organization + admin user
    r = httpx.post(
        f"{live_server}/api/v1/auth/register",
        json={"name": "Admin", "email": "int@example.com", "password": "supersecret123", "organization_name": "IntOrg"},
        timeout=5.0,
    )
    assert r.status_code == 201
    tok = httpx.post(
        f"{live_server}/api/v1/auth/login",
        json={"email": "int@example.com", "password": "supersecret123"},
        timeout=5.0,
    ).json()["access_token"]
    headers = {"Authorization": f"Bearer {tok}"}

    # 2. Run real Monitor with real OS collectors & SQLiteBuffer against live HTTP backend
    state_dir = tmp_path / "agent_state"
    cfg = AgentConfig(
        backend_url=live_server,
        enrollment_key="live-enroll-key",
        state_dir=state_dir,
        top_processes=5,
        collection_interval=1.0,
    )
    monitor = Monitor(cfg)
    try:
        ev1 = monitor.collect_once()
        ev2 = monitor.collect_once()
        monitor.queue.put(ev1)
        monitor.queue.put(ev2)
        sent = monitor.flush()
        assert sent == 2
        assert len(monitor.buffer) == 0

        # Heartbeat over real HTTP
        hb = monitor.client.heartbeat({"buffered": 0, "dropped": 0, **monitor._system.collect()})
        assert hb["status"] == "ok"

        # Credentials persisted with restrictive 0600 permissions
        token_file = state_dir / "agent_token.json"
        assert token_file.exists()
        assert (token_file.stat().st_mode & 0o777) == 0o600
    finally:
        monitor.buffer.close()
        monitor.client.close()

    # 3. Verify backend REST views reflect the real agent telemetry
    agents = httpx.get(f"{live_server}/api/v1/agents", headers=headers, timeout=5.0).json()
    assert len(agents) == 1
    agent_id = agents[0]["id"]
    server_id = agents[0]["server_id"]

    agent_detail = httpx.get(f"{live_server}/api/v1/agents/{agent_id}", headers=headers, timeout=5.0)
    assert agent_detail.status_code == 200

    servers = httpx.get(f"{live_server}/api/v1/servers", headers=headers, timeout=5.0).json()
    assert servers["total"] == 1 and servers["items"][0]["status"] == "online"

    procs = httpx.get(f"{live_server}/api/v1/servers/{server_id}/processes", headers=headers, timeout=5.0).json()
    assert procs["total"] >= 1

    health = httpx.get(f"{live_server}/api/v1/servers/{server_id}/health", headers=headers, timeout=5.0).json()
    assert health["checks"]["agent_connected"] is True

    latest = httpx.get(f"{live_server}/api/v1/metrics/latest", headers=headers, timeout=5.0).json()
    assert len(latest) == 1 and latest[0]["server_id"] == server_id

    # 4. Revoke agent -> subsequent client batch raises FatalTransportError (HTTP 401)
    rev = httpx.post(f"{live_server}/api/v1/agents/{agent_id}/revoke", headers=headers, timeout=5.0)
    assert rev.status_code == 200
    client2 = BackendClient(cfg)
    try:
        with pytest.raises(FatalTransportError):
            client2.send_batch([ev1])
    finally:
        client2.close()
