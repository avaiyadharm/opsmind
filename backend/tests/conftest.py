from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "backend")]

# Set OPSMIND_TEST_DATABASE_URL=postgresql+asyncpg://... to run the suite against PostgreSQL
# (each test gets a fresh schema migrated with Alembic). Default: a temporary SQLite file.
PG_URL = os.environ.get("OPSMIND_TEST_DATABASE_URL")


def database_url(tmp_path) -> str:
    if not PG_URL:
        return f"sqlite+aiosqlite:///{tmp_path}/test.db"
    import sqlalchemy as sa

    sync = PG_URL.replace("+asyncpg", "+psycopg2")
    eng = sa.create_engine(sync, isolation_level="AUTOCOMMIT")
    with eng.connect() as c:
        c.execute(sa.text("DROP SCHEMA public CASCADE"))
        c.execute(sa.text("CREATE SCHEMA public"))
    eng.dispose()
    from app.database.migrate import upgrade_to_head

    upgrade_to_head(PG_URL)
    return PG_URL


@pytest.fixture()
async def app_ctx(tmp_path, monkeypatch):
    """Fresh app + SQLite DB per test; in-memory queue; deterministic AI; hashing embeddings."""
    monkeypatch.setenv("OPSMIND_ENV", "test")
    monkeypatch.setenv("OPSMIND_DATABASE_URL", database_url(tmp_path))
    monkeypatch.setenv("OPSMIND_JWT_SECRET", "test-secret-" + "x" * 40)
    monkeypatch.setenv("OPSMIND_AGENT_ENROLLMENT_KEY", "test-enrollment-key")
    monkeypatch.setenv("OPSMIND_EMBEDDING_BACKEND", "hashing")
    monkeypatch.setenv("OPSMIND_QDRANT_PATH", ":memory:")
    monkeypatch.setenv("OPSMIND_LLM_PROVIDER", "deterministic")
    monkeypatch.setenv("OPSMIND_MODEL_DIR", str(tmp_path / "models"))  # no trained model -> untrained baseline
    monkeypatch.setenv("OPSMIND_RATE_LIMIT_PER_MINUTE", "100000")
    monkeypatch.setenv("OPSMIND_INCIDENT_COOLDOWN_SECONDS", "0")
    from app.core.config import get_settings
    from app.database import session as dbs

    get_settings.cache_clear()
    await dbs.dispose_engine()
    from app.analysis_reset import reset_state
    reset_state()
    from app.main import create_app
    from httpx import ASGITransport, AsyncClient

    app = create_app(get_settings(), start_workers=False)
    async with app.router.lifespan_context(app):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            yield app, client
    await dbs.dispose_engine()
    get_settings.cache_clear()


async def register_and_login(client, email="admin@example.com", org="Org A", password="supersecret123"):
    r = await client.post("/api/v1/auth/register", json={"name": "Admin", "email": email, "password": password,
                                                         "organization_name": org})
    assert r.status_code == 201, r.text
    r = await client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return r.json()


def auth(tokens) -> dict:
    return {"Authorization": f"Bearer {tokens['access_token']}"}


async def register_agent(client, machine_id="machine-0001", hostname="web-01", key="test-enrollment-key"):
    r = await client.post("/api/v1/agents/register", json={
        "enrollment_key": key, "hostname": hostname, "operating_system": "Linux", "kernel_version": "6.1",
        "architecture": "x86_64", "agent_version": "0.1.0", "machine_id": machine_id})
    assert r.status_code == 201, r.text
    d = r.json()
    return d, {"Authorization": f"Agent {d['agent_id']}:{d['token']}"}


async def drain(app, max_rounds: int = 200) -> int:
    """Run queued background tasks synchronously (deterministic tests)."""
    from app.database.session import get_sessionmaker
    from app.workers.outbox import dispatch, dispatch_ai
    from app.workers.runner import WorkerPool

    c = app.state.container
    pool = WorkerPool(c, 1)
    n = 0
    for _ in range(max_rounds):
        async with get_sessionmaker()() as session:
            await dispatch(session, c)
            await dispatch_ai(session, c)
        t = await c.queue.dequeue(timeout=0.01)
        if t is None:
            break
        await pool.handle(t)
        n += 1
    return n


os.environ.setdefault("OPSMIND_ENV", "test")
