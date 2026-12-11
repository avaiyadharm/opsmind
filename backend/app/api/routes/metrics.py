from __future__ import annotations

from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Query
from sqlalchemy import func, select

from app.api.dependencies import AgentDep, ContainerDep, SessionDep, UserDep, org_server
from app.core import tracing
from app.core.errors import AppError
from app.models import Metric, Server
from app.schemas.common import Page
from app.schemas.telemetry import IngestResult, MetricBatchIn, MetricEventIn, MetricOut
from app.services import ingestion
from app.services.metrics_query import aggregate as agg_query
from app.services.metrics_query import auto_bucket

router = APIRouter(prefix="/metrics", tags=["metrics"])


def _range(start: datetime | None, end: datetime | None, minutes: int | None) -> tuple[datetime, datetime]:
    end = end or datetime.now(UTC)
    start = start or end - timedelta(minutes=minutes or 60)
    if start >= end:
        raise AppError("start must be before end")
    if end - start > timedelta(days=31):
        raise AppError("range too large (max 31 days)")
    return start, end


@router.post("/ingest", response_model=IngestResult)
async def ingest(event: MetricEventIn, principal: AgentDep, session: SessionDep, c: ContainerDep):
    with tracing.span(c.tracer_provider, "telemetry.ingest") as traceparent:
        return await ingestion.ingest_events(session, principal.server, [event], traceparent)


@router.post("/batch", response_model=IngestResult)
async def batch(body: MetricBatchIn, principal: AgentDep, session: SessionDep, c: ContainerDep):
    with tracing.span(c.tracer_provider, "telemetry.ingest") as traceparent:
        return await ingestion.ingest_events(session, principal.server, body.events, traceparent)


@router.get("", response_model=Page[MetricOut])
async def list_metrics(user: UserDep, session: SessionDep, server_id: str, start: datetime | None = None,
                       end: datetime | None = None, page: int = Query(1, ge=1), page_size: int = Query(100, ge=1, le=1000)):
    await org_server(session, user, server_id)
    s, e = _range(start, end, 60)
    base = select(Metric).where(Metric.server_id == server_id, Metric.timestamp.between(s, e))
    total = (await session.execute(select(func.count()).select_from(base.subquery()))).scalar_one()
    rows = (await session.execute(base.order_by(Metric.timestamp.desc()).offset((page - 1) * page_size).limit(page_size))).scalars().all()
    return Page(items=[MetricOut.model_validate(r) for r in rows], total=total, page=page, page_size=page_size)


@router.get("/latest")
async def latest(user: UserDep, session: SessionDep):
    rows = (await session.execute(select(Server).where(Server.organization_id == user.organization_id))).scalars().all()
    return [{"server_id": s.id, "hostname": s.hostname, "status": s.status, "last_seen": s.last_seen,
             "is_simulated": s.is_simulated, **{k: v for k, v in (s.latest or {}).items() if k != "per_core"}} for s in rows]


@router.get("/history")
async def history(user: UserDep, session: SessionDep, server_id: str, start: datetime | None = None,
                  end: datetime | None = None, minutes: int | None = Query(None, ge=1, le=44640),
                  bucket: int | None = Query(None, ge=5, le=86400)):
    """Downsampled history (≈≤400 points): raw resolution for short ranges, buckets for long ones."""
    await org_server(session, user, server_id)
    s, e = _range(start, end, minutes)
    b = bucket or auto_bucket(s, e)
    return {"server_id": server_id, "bucket_seconds": b, "start": s, "end": e,
            "points": await agg_query(session, [server_id], s, e, b)}


@router.get("/aggregate")
async def aggregate(user: UserDep, session: SessionDep, server_id: list[str] | None = Query(None),
                    start: datetime | None = None, end: datetime | None = None, minutes: int | None = Query(None, ge=1, le=44640),
                    bucket: int | None = Query(None, ge=5, le=86400), fn: str = Query("avg", pattern="^(avg|max|min)$")):
    ids = server_id or list((await session.execute(select(Server.id).where(Server.organization_id == user.organization_id))).scalars())
    for sid in server_id or []:
        await org_server(session, user, sid)
    s, e = _range(start, end, minutes)
    b = bucket or auto_bucket(s, e)
    return {"bucket_seconds": b, "fn": fn, "points": await agg_query(session, ids, s, e, b, fn) if ids else []}
