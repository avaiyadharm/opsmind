from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Query
from sqlalchemy import func, or_, select

from app.api.dependencies import AgentDep, SessionDep, UserDep
from app.models import LogEntry, Server
from app.schemas.common import Page
from app.schemas.telemetry import LogIngestIn, LogOut
from app.services import ingestion

router = APIRouter(prefix="/logs", tags=["logs"])


@router.post("/ingest")
async def ingest(body: LogIngestIn, principal: AgentDep, session: SessionDep):
    n = await ingestion.ingest_logs(session, principal.server, body.lines)
    return {"accepted": len(body.lines), "stored": n}


async def _query(user, session, server_id, severity, start, end, q, signature, page, page_size):
    base = select(LogEntry, Server.hostname).join(Server, Server.id == LogEntry.server_id).where(
        Server.organization_id == user.organization_id)
    if server_id:
        base = base.where(LogEntry.server_id == server_id)
    if severity:
        base = base.where(LogEntry.severity.in_(severity))
    if start:
        base = base.where(LogEntry.timestamp >= start)
    if end:
        base = base.where(LogEntry.timestamp <= end)
    if signature:
        base = base.where(LogEntry.event_signature == signature)
    if q:
        # parameterised LIKE (no string interpolation into SQL); PostgreSQL could use pg_trgm / tsvector
        escaped = q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        like = f"%{escaped}%"
        base = base.where(or_(LogEntry.message.ilike(like, escape="\\"), LogEntry.source.ilike(like, escape="\\")))
    total = (await session.execute(select(func.count()).select_from(base.subquery()))).scalar_one()
    rows = (await session.execute(base.order_by(LogEntry.timestamp.desc(), LogEntry.id.desc())
                                  .offset((page - 1) * page_size).limit(page_size))).all()
    return Page(items=[LogOut.model_validate(r[0]).model_copy(update={"hostname": r[1]}) for r in rows], total=total,
                page=page, page_size=page_size)


@router.get("", response_model=Page[LogOut])
async def list_logs(user: UserDep, session: SessionDep, server_id: str | None = None,
                    severity: list[str] | None = Query(None), start: datetime | None = None, end: datetime | None = None,
                    signature: str | None = None, page: int = Query(1, ge=1), page_size: int = Query(100, ge=1, le=500)):
    return await _query(user, session, server_id, severity, start, end, None, signature, page, page_size)


@router.get("/search", response_model=Page[LogOut])
async def search_logs(user: UserDep, session: SessionDep, q: str = Query(..., min_length=1, max_length=500),
                      server_id: str | None = None, severity: list[str] | None = Query(None), start: datetime | None = None,
                      end: datetime | None = None, page: int = Query(1, ge=1), page_size: int = Query(100, ge=1, le=500)):
    return await _query(user, session, server_id, severity, start, end, q, None, page, page_size)


@router.get("/signatures")
async def signatures(user: UserDep, session: SessionDep, server_id: str | None = None, limit: int = Query(20, le=100)):
    q = (select(LogEntry.event_signature, LogEntry.severity, func.sum(LogEntry.occurrences).label("n"),
                func.max(LogEntry.message), func.max(LogEntry.timestamp))
         .join(Server, Server.id == LogEntry.server_id).where(Server.organization_id == user.organization_id))
    if server_id:
        q = q.where(LogEntry.server_id == server_id)
    rows = (await session.execute(q.group_by(LogEntry.event_signature, LogEntry.severity)
                                  .order_by(func.sum(LogEntry.occurrences).desc()).limit(limit))).all()
    return [{"signature": r[0], "severity": r[1], "count": int(r[2]), "sample": r[3][:300], "last_seen": r[4]} for r in rows]
