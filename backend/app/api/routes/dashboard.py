from __future__ import annotations

from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Query
from sqlalchemy import case, func, select

from app.api.dependencies import ContainerDep, SessionDep, UserDep
from app.models import Incident, Metric, Server
from app.services.metrics_query import aggregate, auto_bucket

router = APIRouter(prefix="/dashboard", tags=["dashboard"])


@router.get("/summary")
async def summary(user: UserDep, session: SessionDep, c: ContainerDep, minutes: int = Query(60, ge=5, le=10080)):
    org = user.organization_id
    key = f"summary:{org}:{minutes}"
    cached = c.cache.get(key)
    if cached is not None:  # LRU+TTL cache absorbs dashboard polling bursts
        return cached
    now = datetime.now(UTC)
    start = now - timedelta(minutes=minutes)
    counts = (await session.execute(select(
        func.count(), func.sum(case((Server.status == "online", 1), else_=0)),
        func.sum(case((Server.is_simulated.is_(True), 1), else_=0))).where(Server.organization_id == org))).one()
    ids = list((await session.execute(select(Server.id).where(Server.organization_id == org))).scalars())
    avg = (await session.execute(select(func.avg(Metric.cpu_usage), func.avg(Metric.memory_usage), func.avg(Metric.disk_usage))
                                 .where(Metric.server_id.in_(ids), Metric.timestamp >= now - timedelta(minutes=5)))).one() if ids else (None, None, None)
    sev: dict[str, int] = {str(k): int(v) for k, v in (await session.execute(select(Incident.severity, func.count()).where(
        Incident.organization_id == org, Incident.status != "resolved").group_by(Incident.severity))).all()}
    recent = (await session.execute(select(Incident, Server.hostname).outerjoin(Server, Server.id == Incident.server_id)
                                    .where(Incident.organization_id == org).order_by(Incident.detected_at.desc()).limit(8))).all()
    timeline = (await session.execute(select(Incident.detected_at, Incident.severity, Incident.title, Incident.id).where(
        Incident.organization_id == org, Incident.detected_at >= start).order_by(Incident.detected_at))).all()
    bucket = auto_bucket(start, now, 120)
    series = await aggregate(session, ids, start, now, bucket) if ids else []
    total, online, simulated = counts[0] or 0, int(counts[1] or 0), int(counts[2] or 0)
    active = sum(sev.values())
    health = 100.0
    if total:
        health -= 40 * (total - online) / total
    health -= min(40, 15 * sev.get("critical", 0) + 8 * sev.get("high", 0) + 3 * sev.get("medium", 0))
    out = {
        "servers": {"total": total, "online": online, "offline": total - online, "simulated": simulated},
        "incidents": {"active": active, "by_severity": sev},
        "averages": {"cpu": _r(avg[0]), "memory": _r(avg[1]), "disk": _r(avg[2])},
        "health_score": round(max(0.0, health), 1),
        "recent_incidents": [{"id": i.id, "title": i.title, "severity": i.severity, "status": i.status, "hostname": h,
                              "detected_at": i.detected_at, "is_simulated": i.is_simulated} for i, h in recent],
        "anomaly_timeline": [{"t": t, "severity": s, "title": ti, "id": iid} for t, s, ti, iid in timeline],
        "series": series, "bucket_seconds": bucket, "detector": c.detector.model_label,
    }
    c.cache.put(key, out)
    return out


def _r(v):
    return round(float(v), 1) if v is not None else None
