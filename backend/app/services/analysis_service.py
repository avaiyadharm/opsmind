"""ML analysis of newly ingested metrics + threshold alert rules + heartbeat monitoring."""

from __future__ import annotations

import asyncio
import logging
import operator
import time
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.container import Container
from app.core.observability import metrics
from app.models import AlertRule, DetectorCheckpoint, Metric, Server
from app.services import incident_service
from app.services.events import Event, bus
from ml_engine import checkpoint

log = logging.getLogger("opsmind.analysis")
OPS = {">": operator.gt, ">=": operator.ge, "<": operator.lt, "<=": operator.le}
RULE_METRIC_GROUP = {"cpu_usage": "cpu", "load_average": "cpu", "memory_usage": "memory", "disk_usage": "disk",
                     "network_sent": "network", "network_received": "network", "process_count": "processes"}
_warm: set[str] = set()


def reset_host(c: Container, server_id: str) -> None:
    _warm.discard(server_id)
    c.detector.reset_host(server_id)


def _row(m: Metric) -> dict:
    return {"timestamp": m.timestamp, "cpu_usage": m.cpu_usage, "memory_usage": m.memory_usage,
            "disk_usage": m.disk_usage, "network_sent_rate": m.network_sent, "network_recv_rate": m.network_received,
            "load_avg_1": m.load_average, "process_count": m.process_count}


async def analyze_metrics(session: AsyncSession, c: Container, server_id: str, event_ids: list[str]) -> int:
    server = await session.get(Server, server_id)
    if server is None:
        return 0
    det = c.detector
    rows = (await session.execute(select(Metric).where(Metric.server_id == server_id, Metric.event_id.in_(event_ids))
                                  .order_by(Metric.timestamp, Metric.id))).scalars().all()
    if not rows:
        return 0
    saved = await session.get(DetectorCheckpoint, server_id)
    if server_id not in _warm:
        restored = saved is not None and checkpoint.restore(det, server_id, saved.state)
        if not restored:
            if saved:
                log.warning("Incompatible ML checkpoint for %s; warming from prior metrics", server_id)
            hist = (await session.execute(select(Metric).where(Metric.server_id == server_id,
                                                               Metric.timestamp < rows[0].timestamp)
                                          .order_by(Metric.timestamp.desc(), Metric.id.desc()).limit(det.history))).scalars().all()
            for m in reversed(hist):
                await asyncio.to_thread(det.observe, server_id, _row(m))
        _warm.add(server_id)
    rules = (await session.execute(select(AlertRule).where(AlertRule.organization_id == server.organization_id,
                                                           AlertRule.enabled.is_(True)))).scalars().all()
    incidents = 0
    updates: list[incident_service.IncidentUpdate] = []
    events: list[Event] = []
    for m in rows:
        t0 = time.perf_counter()
        res = await asyncio.to_thread(det.observe, server_id, _row(m))  # CPU-bound -> thread, keeps loop responsive
        metrics.observe("ml_inference_seconds", time.perf_counter() - t0)
        if res is None:
            continue
        m.anomaly_score, m.is_anomaly = res.score, res.is_anomaly
        if res.is_anomaly:
            events.append(Event("anomaly.detected", server.organization_id, {
                "server_id": server_id, "t": res.timestamp.isoformat(), "score": res.score, "confirmed": res.confirmed,
                "contributors": res.contributors}, server_id))
        # Only open incidents for confirmed AND explainable anomalies (at least one metric with
        # robust deviation >= 3); unexplained multivariate blips are recorded on the metric only.
        if res.confirmed and res.contributors:
            if await incident_service.record_anomaly(session, c.queue, server, m.timestamp, res.score, res.contributors,
                                                     det.model_label, deferred=updates):
                incidents += 1
        for r in rules:
            v = getattr(m, r.metric, None)
            if v is not None and OPS[r.condition](v, r.threshold) and await _sustained(session, server_id, r, m.timestamp):
                await incident_service.record_anomaly(
                    session, c.queue, server, m.timestamp, None,
                    [{"metric": RULE_METRIC_GROUP[r.metric], "deviation": None, "rule": r.name, "value": v}],
                    f"alert rule '{r.name}'", rule={"name": r.name, "severity": r.severity,
                                                    "metric_group": RULE_METRIC_GROUP[r.metric]}, deferred=updates)
    state = checkpoint.serialize(det, server_id)
    if state is not None:
        if saved is None:
            session.add(DetectorCheckpoint(server_id=server_id, state=state))
        else:
            saved.state = state
    await session.commit()
    for event in events:
        await bus.publish(event)
    for update in updates:
        await update.publish(c.queue)
    return incidents


async def _sustained(session: AsyncSession, server_id: str, rule: AlertRule, ts: datetime) -> bool:
    if rule.duration_seconds <= 0:
        return True
    vals = (await session.execute(select(getattr(Metric, rule.metric)).where(
        Metric.server_id == server_id, Metric.timestamp.between(ts - timedelta(seconds=rule.duration_seconds), ts)))).scalars().all()
    return len(vals) >= 2 and all(v is not None and OPS[rule.condition](v, rule.threshold) for v in vals)


async def check_heartbeats(session: AsyncSession, c: Container) -> int:
    """Mark servers offline when telemetry stops and open a 'missing heartbeat' incident."""
    cutoff = datetime.now(UTC) - timedelta(seconds=c.settings.heartbeat_timeout_seconds)
    stale = (await session.execute(select(Server).where(Server.status == "online", Server.last_seen < cutoff))).scalars().all()
    for s in stale:
        s.status = "offline"
        await session.commit()
        await bus.publish(Event("server.status", s.organization_id, {"server_id": s.id, "status": "offline",
                                                                     "hostname": s.hostname}, s.id))
        await incident_service.record_anomaly(
            session, c.queue, s, datetime.now(UTC), float(c.settings.heartbeat_timeout_seconds),
            [{"metric": "telemetry_gap", "deviation": None}], "heartbeat monitor",
            rule={"name": "Missing heartbeat", "severity": "high" if s.importance >= 2 else "medium",
                  "metric_group": "telemetry_gap"})
    return len(stale)


async def apply_retention(session: AsyncSession, c: Container) -> dict[str, int]:
    from sqlalchemy import delete

    from app.models import LogEntry, ProcessSnapshot

    now = datetime.now(UTC)
    out = {}
    for model, days in ((Metric, c.settings.metrics_retention_days), (LogEntry, c.settings.logs_retention_days),
                        (ProcessSnapshot, 2)):
        res = await session.execute(delete(model).where(model.timestamp < now - timedelta(days=days)))
        out[model.__tablename__] = res.rowcount or 0
    await session.commit()
    return out

