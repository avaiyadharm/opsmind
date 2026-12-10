from __future__ import annotations

from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Query
from pydantic import BaseModel, Field
from sqlalchemy import case, func, or_, select

from app.api.dependencies import AdminDep, SessionDep, UserDep, org_server
from app.models import Agent, Incident, Metric, ProcessSnapshot, Server
from app.schemas.common import Page
from app.schemas.telemetry import ProcessOut, ServerOut
from app.services.audit import audit

router = APIRouter(prefix="/servers", tags=["servers"])
SORTS = {"hostname": Server.hostname, "last_seen": Server.last_seen, "status": Server.status,
         "registered_at": Server.registered_at}


async def _enrich(session, servers: list[Server]) -> list[ServerOut]:
    ids = [s.id for s in servers]
    inc = dict((await session.execute(select(Incident.server_id, func.count()).where(
        Incident.server_id.in_(ids), Incident.status != "resolved").group_by(Incident.server_id))).all())
    ver = dict((await session.execute(select(Agent.server_id, func.max(Agent.version)).where(
        Agent.server_id.in_(ids), Agent.status == "active").group_by(Agent.server_id))).all())
    return [ServerOut.model_validate(s).model_copy(update={"active_incidents": inc.get(s.id, 0), "agent_version": ver.get(s.id)})
            for s in servers]


@router.get("", response_model=Page[ServerOut])
async def list_servers(user: UserDep, session: SessionDep, q: str | None = None, status: str | None = None,
                       simulated: bool | None = None, sort: str = Query("hostname", pattern="^-?(hostname|last_seen|status|registered_at)$"),
                       page: int = Query(1, ge=1), page_size: int = Query(50, ge=1, le=500)):
    base = select(Server).where(Server.organization_id == user.organization_id)
    if q:
        base = base.where(or_(Server.hostname.ilike(f"%{q}%"), Server.operating_system.ilike(f"%{q}%")))
    if status:
        base = base.where(Server.status == status)
    if simulated is not None:
        base = base.where(Server.is_simulated.is_(simulated))
    total = (await session.execute(select(func.count()).select_from(base.subquery()))).scalar_one()
    col = SORTS[sort.lstrip("-")]
    rows = (await session.execute(base.order_by(col.desc() if sort.startswith("-") else col)
                                  .offset((page - 1) * page_size).limit(page_size))).scalars().all()
    return Page(items=await _enrich(session, list(rows)), total=total, page=page, page_size=page_size)


@router.get("/{server_id}", response_model=ServerOut)
async def get_server(server_id: str, user: UserDep, session: SessionDep):
    return (await _enrich(session, [await org_server(session, user, server_id)]))[0]


class ServerUpdate(BaseModel):
    importance: int | None = Field(None, ge=1, le=3)
    tags: dict | None = None


@router.patch("/{server_id}", response_model=ServerOut)
async def update_server(server_id: str, body: ServerUpdate, user: AdminDep, session: SessionDep):
    s = await org_server(session, user, server_id)
    if body.importance is not None:
        s.importance = body.importance
    if body.tags is not None:
        s.tags = body.tags
    audit(session, user.organization_id, user.id, "server.update", "server", s.id, **body.model_dump(exclude_none=True))
    await session.commit()
    return (await _enrich(session, [s]))[0]


@router.get("/{server_id}/processes", response_model=Page[ProcessOut])
async def processes(server_id: str, user: UserDep, session: SessionDep, q: str | None = None,
                    sort: str = Query("-cpu_usage", pattern="^-?(cpu_usage|memory_usage|pid|process_name|thread_count|running_seconds)$"),
                    page: int = Query(1, ge=1), page_size: int = Query(100, ge=1, le=500), at: datetime | None = None):
    await org_server(session, user, server_id)
    tq = select(func.max(ProcessSnapshot.timestamp)).where(ProcessSnapshot.server_id == server_id)
    if at:
        tq = tq.where(ProcessSnapshot.timestamp <= at)
    ts = (await session.execute(tq)).scalar_one()
    if ts is None:
        return Page(items=[], total=0, page=page, page_size=page_size)
    base = select(ProcessSnapshot).where(ProcessSnapshot.server_id == server_id, ProcessSnapshot.timestamp == ts)
    if q:
        base = base.where(ProcessSnapshot.process_name.ilike(f"%{q}%"))
    total = (await session.execute(select(func.count()).select_from(base.subquery()))).scalar_one()
    col = getattr(ProcessSnapshot, sort.lstrip("-"))
    rows = (await session.execute(base.order_by(col.desc().nulls_last() if sort.startswith("-") else col)
                                  .offset((page - 1) * page_size).limit(page_size))).scalars().all()
    return Page(items=[ProcessOut.model_validate(r) for r in rows], total=total, page=page, page_size=page_size)


@router.get("/{server_id}/health")
async def health(server_id: str, user: UserDep, session: SessionDep):
    s = await org_server(session, user, server_id)
    now = datetime.now(UTC)
    last = s.last_seen if s.last_seen is None or s.last_seen.tzinfo else s.last_seen.replace(tzinfo=UTC)
    recent = (await session.execute(select(func.count(), func.sum(case((Metric.is_anomaly.is_(True), 1), else_=0)))
                                    .where(Metric.server_id == s.id, Metric.timestamp >= now - timedelta(minutes=15)))).one()
    open_inc = (await session.execute(select(Incident.severity, func.count()).where(
        Incident.server_id == s.id, Incident.status != "resolved").group_by(Incident.severity))).all()
    lat = s.latest or {}
    checks = {
        "agent_connected": s.status == "online",
        "seconds_since_last_seen": round((now - last).total_seconds(), 1) if last else None,
        "cpu_ok": (lat.get("cpu") or 0) < 90, "memory_ok": (lat.get("memory") or 0) < 90, "disk_ok": (lat.get("disk") or 0) < 90,
    }
    sev: dict[str, int] = {str(k): int(v) for k, v in open_inc}
    score = 100 - 40 * (not checks["agent_connected"]) - 10 * sum(not checks[k] for k in ("cpu_ok", "memory_ok", "disk_ok")) \
        - 20 * sev.get("critical", 0) - 10 * sev.get("high", 0) - 5 * sev.get("medium", 0)
    return {"server_id": s.id, "status": s.status, "health_score": max(0, score), "checks": checks,
            "open_incidents": sev, "samples_15m": recent[0], "anomalous_samples_15m": int(recent[1] or 0)}
