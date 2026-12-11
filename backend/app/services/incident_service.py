"""Incident engine: severity scoring, grouping/dedup, cooldowns, evidence, lifecycle."""

from __future__ import annotations

import hashlib
import logging
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import and_, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.errors import Conflict
from app.models import Incident, IncidentEvent, IncidentEvidence, LogEntry, ProcessSnapshot, Server
from app.repositories import IncidentRepository
from app.services.dependency_service import impact_for_server
from app.services.events import Event, bus
from app.workers.queue import AI_QUEUE, QueueFull, Task, TaskQueue

log = logging.getLogger("opsmind.incidents")

ACTIVE = ("open", "acknowledged", "investigating")
TRANSITIONS = {
    "open": {"acknowledged", "investigating", "resolved"},
    "acknowledged": {"investigating", "resolved"},
    "investigating": {"resolved", "acknowledged"},
    "resolved": {"open"},  # reopen
}
SEV_ORDER = ["info", "low", "medium", "high", "critical"]
SEV_PRIORITY = {"critical": 0, "high": 1, "medium": 2, "low": 3, "info": 4}
METRIC_TITLES = {"cpu": "High CPU utilization", "memory": "Abnormal memory usage", "disk": "Disk usage anomaly",
                 "network": "Network throughput anomaly", "processes": "Process count anomaly",
                 "telemetry_gap": "Missing telemetry / heartbeat"}


def utcnow() -> datetime:
    return datetime.now(UTC)


def _aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


def compute_severity(max_deviation: float, occurrences: int, n_metrics: int, n_impacted: int, recurrences: int,
                     importance: int, rule_severity: str | None = None) -> str:
    """Configurable additive score -> level. Each factor is capped so no single input dominates.

    magnitude   0..3   (robust-z deviation of the strongest metric: >3, >6, >10)
    duration    0..2   (consecutive anomalous samples: >=6, >=24 ≈ 30 s, 2 min at 5 s)
    breadth     0..2   (number of affected metrics)
    blast       0..2   (number of impacted services from the dependency graph)
    recurrence  0..1   (similar incident in the last 7 days)
    importance  0..2   (declared business criticality 1..3)
    """
    score = (sum(max_deviation > t for t in (3, 6, 10)) + sum(occurrences >= t for t in (6, 24))
             + min(2, max(0, n_metrics - 1)) + min(2, n_impacted // 2 + (1 if n_impacted else 0))
             + (1 if recurrences else 0) + (importance - 1))
    level = "info" if score <= 2 else "low" if score <= 4 else "medium" if score <= 6 else "high" if score <= 8 else "critical"
    if rule_severity and SEV_ORDER.index(rule_severity) > SEV_ORDER.index(level):
        level = rule_severity
    return level


def fingerprint(server_id: str, metrics: list[str]) -> str:
    return hashlib.sha1(f"{server_id}|{','.join(sorted(set(metrics)))}".encode(), usedforsecurity=False).hexdigest()


async def add_event(session: AsyncSession, incident_id: str, kind: str, message: str, user_id: str | None = None,
                    **data: Any) -> None:
    session.add(IncidentEvent(incident_id=incident_id, kind=kind, message=message, user_id=user_id, data=data))


@dataclass
class IncidentUpdate:
    event: Event
    diagnosis: Task | None

    async def publish(self, queue: TaskQueue) -> None:
        await bus.publish(self.event)
        if self.diagnosis is not None:
            try:
                await queue.enqueue(self.diagnosis)
            except QueueFull:
                log.warning("Diagnosis queue is full for %s", self.diagnosis.key)


async def _record_update(session: AsyncSession, queue: TaskQueue, inc: Incident, server: Server, kind: str,
                         diagnose: bool, deferred: list[IncidentUpdate] | None) -> None:
    task = Task("diagnose_incident", {"incident_id": inc.id}, priority=SEV_PRIORITY[inc.severity],
                key=f"diagnose:{inc.id}:{inc.severity}", queue=AI_QUEUE) if diagnose else None
    update = IncidentUpdate(Event(kind, inc.organization_id, _brief(inc, server), server.id), task)
    if deferred is None:
        await session.commit()
        await update.publish(queue)
    else:
        await session.flush()
        deferred.append(update)


async def record_anomaly(session: AsyncSession, queue: TaskQueue, server: Server, ts: datetime, score: float | None,
                         contributors: list[dict], model: str, rule: dict | None = None,
                         deferred: list[IncidentUpdate] | None = None) -> Incident | None:
    """Create or update an incident for a confirmed anomaly. Group into an active incident
    for the same server within the grouping window instead of creating one per sample."""
    s = get_settings()
    contributors = sorted(contributors, key=lambda c: -(c.get("deviation") or 0))
    metrics_hit = [c["metric"] for c in contributors] or ([rule["metric_group"]] if rule else ["unknown"])
    max_dev = max([c.get("deviation") or 0.0 for c in contributors] or [0.0])
    window_start = ts - timedelta(seconds=s.incident_group_window_seconds)
    active = await IncidentRepository(session).latest_active_for_server(server.id, ACTIVE, window_start)
    impacted, upstream, importance = await impact_for_server(session, server.organization_id, server.id)
    if active is not None:
        by_metric: dict[str, dict] = {m["metric"]: dict(m) for m in active.affected_metrics}
        for c in contributors:
            prev = by_metric.get(c["metric"])
            if prev is None or (c.get("deviation") or 0) > (prev.get("deviation") or 0):
                by_metric[c["metric"]] = dict(c)
        active.affected_metrics = list(by_metric.values())
        active.occurrence_count += 1
        active.last_seen_at = ts
        if score is not None:  # rule/heartbeat triggers carry no model score
            active.anomaly_score = max(active.anomaly_score or 0.0, score)
        new_sev = compute_severity(max([max_dev] + [c.get("deviation") or 0 for c in active.affected_metrics]),
                                   active.occurrence_count, len(active.affected_metrics), len(impacted), 0, importance,
                                   rule.get("severity") if rule else None)
        escalated = SEV_ORDER.index(new_sev) > SEV_ORDER.index(active.severity)
        if escalated:
            await add_event(session, active.id, "escalated", f"Severity escalated {active.severity} → {new_sev}")
            active.severity = new_sev
        await _record_update(session, queue, active, server, "incident.updated", escalated, deferred)
        return active

    fp = fingerprint(server.id, metrics_hit)
    cooldown_from = ts - timedelta(seconds=s.incident_cooldown_seconds)
    recently_resolved = (await session.execute(select(Incident.id).where(
        Incident.fingerprint == fp, Incident.status == "resolved", Incident.resolved_at >= cooldown_from))).first()
    if recently_resolved:
        log.info("anomaly on %s suppressed by cooldown (fingerprint %s)", server.hostname, fp[:8])
        return None
    recurrences = (await session.execute(select(func.count()).select_from(Incident).where(
        Incident.fingerprint == fp, Incident.detected_at >= ts - timedelta(days=7)))).scalar_one()
    severity = compute_severity(max_dev, s.anomaly_min_consecutive, len(metrics_hit), len(impacted), recurrences,
                                max(importance, server.importance), rule.get("severity") if rule else None)
    names = [METRIC_TITLES.get(m, m) for m in metrics_hit[:2]]
    title = (rule["name"] if rule else " + ".join(names)) + f" on {server.hostname}"
    inc = Incident(organization_id=server.organization_id, server_id=server.id, title=title[:300],
                   description=(f"Detected by {model}{f' (score {score:.3f})' if score is not None else ''}. Contributing metrics: "
                                + ", ".join(f"{c['metric']} (robust deviation {c.get('deviation')})" for c in contributors)
                                if contributors else f"Detected by {model}."),
                   severity=severity, status="open", anomaly_score=score, fingerprint=fp,
                   affected_metrics=contributors or [{"metric": m, "deviation": None} for m in metrics_hit],
                   detected_at=ts, last_seen_at=ts, is_simulated=server.is_simulated)
    session.add(inc)
    await session.flush()
    await collect_evidence(session, inc, server, ts, impacted, upstream)
    await add_event(session, inc.id, "detected", f"Incident opened by {model}", score=score,
                    impacted_services=impacted, recurrences=recurrences)
    await _record_update(session, queue, inc, server, "incident.created", True, deferred)
    return inc


async def collect_evidence(session: AsyncSession, inc: Incident, server: Server, ts: datetime, impacted: list[str],
                           upstream: list[str]) -> None:
    """Snapshot evidence at detection time (structured references, not unbounded raw dumps)."""
    session.add(IncidentEvidence(incident_id=inc.id, evidence_type="metric", evidence_reference=f"server:{server.id}@{ts.isoformat()}",
                                 timestamp=ts, details={"latest": server.latest, "contributors": inc.affected_metrics}))
    snap_ts = (await session.execute(select(func.max(ProcessSnapshot.timestamp)).where(
        ProcessSnapshot.server_id == server.id, ProcessSnapshot.timestamp <= ts + timedelta(seconds=60)))).scalar_one()
    if snap_ts:
        procs = (await session.execute(select(ProcessSnapshot).where(ProcessSnapshot.server_id == server.id,
                                                                     ProcessSnapshot.timestamp == snap_ts)
                                       .order_by(ProcessSnapshot.cpu_usage.desc()).limit(8))).scalars().all()
        session.add(IncidentEvidence(incident_id=inc.id, evidence_type="process", evidence_reference=f"snapshot@{_aware(snap_ts).isoformat()}",
                                     timestamp=snap_ts, details={"processes": [
                                         {"pid": p.pid, "name": p.process_name, "cpu_percent": p.cpu_usage,
                                          "memory_percent": p.memory_usage, "num_threads": p.thread_count, "status": p.status}
                                         for p in procs]}))
    sigs = await log_signatures(session, server.id, ts - timedelta(minutes=10), ts + timedelta(minutes=2))
    if sigs:
        session.add(IncidentEvidence(incident_id=inc.id, evidence_type="log", evidence_reference=f"logs:{server.id}",
                                     timestamp=ts, details={"signatures": sigs[:10]}))
    if impacted or upstream:
        session.add(IncidentEvidence(incident_id=inc.id, evidence_type="dependency", evidence_reference="service-graph",
                                     timestamp=ts, details={"impacted": impacted, "upstream": upstream}))


async def log_signatures(session: AsyncSession, server_id: str, start: datetime, end: datetime) -> list[dict]:
    rows = (await session.execute(
        select(LogEntry.event_signature, LogEntry.severity, func.sum(LogEntry.occurrences), func.max(LogEntry.message),
               func.min(LogEntry.timestamp))
        .where(LogEntry.server_id == server_id, LogEntry.timestamp.between(start, end),
               LogEntry.severity.in_(("WARNING", "ERROR", "CRITICAL")))
        .group_by(LogEntry.event_signature, LogEntry.severity).order_by(func.sum(LogEntry.occurrences).desc()).limit(20))).all()
    return [{"signature": r[0], "severity": r[1], "count": int(r[2]), "sample": r[3][:500],
             "first_seen": _aware(r[4]).isoformat()} for r in rows]


async def transition(session: AsyncSession, inc: Incident, new_status: str, user_id: str, note: str | None = None) -> Incident:
    if new_status == inc.status:
        return inc
    if new_status not in TRANSITIONS[inc.status]:
        raise Conflict(f"cannot transition incident from {inc.status} to {new_status}")
    old = inc.status
    inc.status = new_status
    now = utcnow()
    if new_status == "acknowledged" and inc.acknowledged_at is None:
        inc.acknowledged_at = now
    if new_status == "resolved":
        inc.resolved_at = now
    if new_status == "open":
        inc.resolved_at = None
    await add_event(session, inc.id, "status", f"{old} → {new_status}" + (f": {note}" if note else ""), user_id)
    await session.commit()
    await bus.publish(Event("incident.updated", inc.organization_id, _brief(inc, None), inc.server_id))
    return inc


async def get_scoped(session: AsyncSession, org_id: str, incident_id: str) -> Incident:
    return await IncidentRepository(session).get_for_org(org_id, incident_id)


async def related_incidents(session: AsyncSession, inc: Incident, limit: int = 5) -> list[Incident]:
    metrics = {m["metric"] for m in inc.affected_metrics}
    cands = (await session.execute(select(Incident).where(
        Incident.organization_id == inc.organization_id, Incident.id != inc.id,
        and_(Incident.detected_at >= inc.detected_at - timedelta(days=30)))
        .order_by(Incident.detected_at.desc()).limit(200))).scalars().all()

    def sim(o: Incident) -> float:
        om = {m["metric"] for m in o.affected_metrics}
        jacc = len(metrics & om) / len(metrics | om) if metrics | om else 0
        return jacc + (0.5 if o.server_id == inc.server_id else 0) + (0.3 if o.status == "resolved" and o.resolution_notes else 0)

    return [o for o in sorted(cands, key=sim, reverse=True) if sim(o) > 0.5][:limit]


def _brief(inc: Incident, server: Server | None) -> dict:
    return {"id": inc.id, "title": inc.title, "severity": inc.severity, "status": inc.status, "server_id": inc.server_id,
            "hostname": server.hostname if server else None, "detected_at": _aware(inc.detected_at).isoformat(),
            "anomaly_score": inc.anomaly_score, "occurrence_count": inc.occurrence_count,
            "is_simulated": inc.is_simulated}
