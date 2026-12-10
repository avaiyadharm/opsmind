from __future__ import annotations

import asyncio

from fastapi import APIRouter, Response
from sqlalchemy import text

from app.api.dependencies import ContainerDep
from app.core.observability import metrics
from app.database.session import get_sessionmaker

router = APIRouter(tags=["health"])


@router.get("/health")
async def health():
    """Liveness: the process is up and the event loop responds."""
    return {"status": "ok"}


@router.get("/ready")
async def ready(c: ContainerDep, response: Response):
    """Readiness: dependencies reachable. AI components are reported but optional —
    monitoring stays 'ready' when the LLM or vector DB is down (graceful degradation)."""
    checks: dict[str, dict] = {}
    try:
        async with get_sessionmaker()() as s:
            await asyncio.wait_for(s.execute(text("SELECT 1")), 3)
        checks["database"] = {"ok": True}
    except Exception as exc:
        checks["database"] = {"ok": False, "error": type(exc).__name__}
    try:
        checks["queue"] = {"ok": True, **(await asyncio.wait_for(c.queue.stats(), 3))}
    except Exception as exc:
        checks["queue"] = {"ok": False, "error": type(exc).__name__}
    checks["vector_db"] = {"ok": c._rag.store.healthy() if c._rag else None, "loaded": c._rag is not None, "optional": True}
    checks["llm"] = {"ok": (await c.provider.health()) if c.provider else True, "provider": c.settings.llm_provider,
                     "optional": True, "error": c.provider_error}
    checks["ml"] = {"ok": True, "detector": c.detector.model_label}
    ok = checks["database"]["ok"] and checks["queue"]["ok"]
    response.status_code = 200 if ok else 503
    return {"status": "ready" if ok else "degraded", "checks": checks}


@router.get("/metrics", include_in_schema=False)
async def prometheus():
    return Response(metrics.render_prometheus(), media_type="text/plain; version=0.0.4")


@router.get("/api/v1/system/metrics", tags=["health"])
async def internal_metrics():
    snap = metrics.snapshot()
    snap["latency_p95_s"] = {"http": metrics.quantile("http_request_seconds", 0.95, route="/api/v1/metrics/batch")}
    return snap
