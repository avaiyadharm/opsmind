from __future__ import annotations

from typing import Any


async def register_and_login(
    client: Any,
    email: str = "admin@example.com",
    org: str = "Org A",
    password: str = "supersecret123",
) -> dict[str, Any]:
    r = await client.post(
        "/api/v1/auth/register",
        json={"name": "Admin", "email": email, "password": password, "organization_name": org},
    )
    assert r.status_code == 201, r.text
    r = await client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return r.json()


def auth(tokens: dict[str, Any]) -> dict[str, str]:
    return {"Authorization": f"Bearer {tokens['access_token']}"}


async def register_agent(
    client: Any,
    machine_id: str = "machine-0001",
    hostname: str = "web-01",
    key: str = "test-enrollment-key",
) -> tuple[dict[str, Any], dict[str, str]]:
    r = await client.post(
        "/api/v1/agents/register",
        json={
            "enrollment_key": key,
            "hostname": hostname,
            "operating_system": "Linux",
            "kernel_version": "6.1",
            "architecture": "x86_64",
            "agent_version": "0.1.0",
            "machine_id": machine_id,
        },
    )
    assert r.status_code == 201, r.text
    d = r.json()
    return d, {"Authorization": f"Agent {d['agent_id']}:{d['token']}"}


async def drain(app: Any, max_rounds: int = 200) -> int:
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
