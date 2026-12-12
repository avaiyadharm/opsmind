"""Builds the evidence bundle from the DB, runs the AI engine, persists the diagnosis."""

from __future__ import annotations

import re
import time
from datetime import timedelta

from sqlalchemy import String, cast, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from ai_engine.assistant import Assistant
from ai_engine.context import IncidentContext
from ai_engine.diagnosis import DiagnosisEngine
from ai_engine.tools.registry import Tool, ToolRegistry, metric_key, ranked_metric
from app.core.container import Container
from app.core.observability import metrics
from app.models import AIDiagnosis, Incident, IncidentEvidence, LogEntry, Metric, ProcessSnapshot, Server
from app.services import incident_service, knowledge_service
from app.services.events import Event, bus
from rag_engine.generation.context import EvidenceItem

FIELDS = {"cpu": Metric.cpu_usage, "memory": Metric.memory_usage, "disk": Metric.disk_usage,
          "network_recv": Metric.network_received, "network_sent": Metric.network_sent, "load": Metric.load_average,
          "processes": Metric.process_count}
UNITS = {"network_recv": "bytes/s", "network_sent": "bytes/s", "load": "load", "processes": "count"}


async def metric_summary(session: AsyncSession, server_id: str, ts, before_min: int = 30) -> dict[str, dict]:
    out = {}
    base_q = select(*[func.avg(c) for c in FIELDS.values()]).where(
        Metric.server_id == server_id, Metric.timestamp.between(ts - timedelta(minutes=before_min), ts - timedelta(minutes=1)))
    peak_q = select(*[func.max(c) for c in FIELDS.values()]).where(
        Metric.server_id == server_id, Metric.timestamp.between(ts - timedelta(minutes=2), ts + timedelta(minutes=10)))
    base = (await session.execute(base_q)).one()
    peak = (await session.execute(peak_q)).one()
    latest = (await session.execute(select(Metric).where(Metric.server_id == server_id).order_by(Metric.timestamp.desc())
                                    .limit(1))).scalar_one_or_none()
    cur = {"cpu": latest.cpu_usage, "memory": latest.memory_usage, "disk": latest.disk_usage,
           "network_recv": latest.network_received, "network_sent": latest.network_sent, "load": latest.load_average,
           "processes": latest.process_count} if latest else {}
    for i, k in enumerate(FIELDS):
        if base[i] is None and peak[i] is None:
            continue
        out[k] = {"baseline": round(float(base[i] or 0), 2), "current": round(float(cur.get(k) or 0), 2),
                  "peak": round(float(peak[i] or 0), 2), "unit": UNITS.get(k, "%")}
    return out


async def build_context(session: AsyncSession, inc: Incident) -> IncidentContext:
    server = await session.get(Server, inc.server_id) if inc.server_id else None
    ts = incident_service._aware(inc.detected_at)
    ev = {e.evidence_type: e.details for e in (await session.execute(
        select(IncidentEvidence).where(IncidentEvidence.incident_id == inc.id))).scalars()}
    sigs = await incident_service.log_signatures(session, inc.server_id, ts - timedelta(minutes=10), ts + timedelta(minutes=5)) \
        if inc.server_id else []
    related = await incident_service.related_incidents(session, inc)
    deps = ev.get("dependency", {})
    return IncidentContext(
        incident_id=inc.id, title=inc.title, severity=inc.severity, detected_at=ts.isoformat(),
        hostname=server.hostname if server else "unknown", anomaly_score=inc.anomaly_score,
        affected_metrics=[m for m in inc.affected_metrics if m.get("metric")],
        metric_summary=await metric_summary(session, inc.server_id, ts) if inc.server_id else {},
        processes=ev.get("process", {}).get("processes", []), log_signatures=sigs,
        impacted_services=deps.get("impacted", []), upstream_services=deps.get("upstream", []),
        similar_incidents=[{"title": r.title, "resolution_notes": r.resolution_notes, "status": r.status} for r in related],
        is_simulated=inc.is_simulated)


async def diagnose(session: AsyncSession, c: Container, incident_id: str, org_id: str | None = None) -> AIDiagnosis:
    inc = await session.get(Incident, incident_id)
    if inc is None or (org_id and inc.organization_id != org_id):
        from app.core.errors import NotFound

        raise NotFound("incident not found")
    ctx = await build_context(session, inc)

    async def retriever(query: str):
        try:
            results, _, _ = await knowledge_service.search(session, c, inc.organization_id, query, "hybrid", 4)
            return results
        except Exception:
            return []  # vector DB / embedder failure -> diagnose without documents

    t0 = time.perf_counter()
    engine = DiagnosisEngine(c.provider, retriever, c.settings.context_token_budget, c.settings.llm_timeout_seconds + 30,
                             hybrid_routing=c.settings.llm_hybrid_routing)
    result = await engine.run(ctx)
    metrics.observe("diagnosis_seconds", time.perf_counter() - t0, model=result.model_name)
    r = result.report
    diag = AIDiagnosis(
        incident_id=inc.id, summary=r.incident_summary,
        potential_root_causes=[rc.model_dump() for rc in r.potential_root_causes],
        evidence=[{"id": e.id, "kind": e.kind, "title": e.title, "content": e.content[:1500]} for e in result.evidence],
        recommendations=r.recommended_actions, uncertainty=r.uncertainty, report=r.model_dump(), trace=result.trace,
        model_name=result.model_name)
    session.add(diag)
    await incident_service.add_event(session, inc.id, "diagnosis",
                                     f"AI diagnosis generated by {result.model_name}"
                                     + (" (fallback: LLM unavailable/invalid)" if result.used_fallback else ""))
    await session.commit()
    await bus.publish(Event("incident.diagnosed", inc.organization_id, {"id": inc.id, "diagnosis_id": diag.id,
                                                                        "model": result.model_name}, inc.server_id))
    return diag


def build_assistant(session: AsyncSession, c: Container, org_id: str) -> Assistant:
    """Read-only tools scoped to the caller's organisation."""

    async def fleet_metrics(query: str = "", server_id: str | None = None) -> list[EvidenceItem]:
        q = select(Server).where(Server.organization_id == org_id)
        if server_id:
            q = q.where(Server.id == server_id)
        if re.search(r"\b(avg|average|mean)\b", query, re.I) and (key := metric_key(query)):
            population = q.with_only_columns(Server.latest[key].as_float().label("value")).subquery()
            average, count = (await session.execute(
                select(func.avg(population.c.value), func.count(population.c.value))
            )).one()
            if average is None:
                return []
            unit = "B/s" if key == "net_recv" else "%"
            return [EvidenceItem("M", "metric", f"Average across {count} hosts with recorded values",
                                 f"{key}={average:.1f}{unit}", 0)]
        if re.search(r"\bonline\b", query, re.I):
            q = q.where(Server.status == "online")
        if key := ranked_metric(query):
            value = Server.latest[key].as_float()
            q = q.where(value.is_not(None)).order_by(value.desc(), Server.hostname, Server.id).limit(1)
        else:
            q = q.order_by(Server.hostname, Server.id).limit(8)
        servers = (await session.scalars(q)).all()
        return [EvidenceItem("M", "metric", f"{s.hostname} ({s.status}{', simulated' if s.is_simulated else ''})",
                             f"cpu={_f(s.latest.get('cpu'))}% memory={_f(s.latest.get('memory'))}% disk={_f(s.latest.get('disk'))}% "
                             f"load={_f(s.latest.get('load'))} net_recv={_f(s.latest.get('net_recv'))}B/s "
                             f"processes={s.latest.get('processes')} last_seen={s.last_seen}", 0) for s in servers]

    async def top_processes(query: str = "", server_id: str | None = None) -> list[EvidenceItem]:
        timestamps = (
            select(ProcessSnapshot.server_id, func.max(ProcessSnapshot.timestamp).label("timestamp"))
            .join(Server, Server.id == ProcessSnapshot.server_id)
            .where(Server.organization_id == org_id)
        )
        if server_id:
            timestamps = timestamps.where(Server.id == server_id)
        latest = timestamps.group_by(ProcessSnapshot.server_id).subquery()
        value = ProcessSnapshot.cpu_usage if metric_key(query) == "cpu" else ProcessSnapshot.memory_usage
        q = (
            select(ProcessSnapshot, Server.hostname)
            .join(Server, Server.id == ProcessSnapshot.server_id)
            .join(latest, (latest.c.server_id == ProcessSnapshot.server_id) &
                          (latest.c.timestamp == ProcessSnapshot.timestamp))
            .where(value.is_not(None))
            .order_by(value.desc(), Server.hostname, ProcessSnapshot.pid)
            .limit(5)
        )
        return [EvidenceItem("P", "process", f"{p.process_name} on {host}",
                             f"pid={p.pid} cpu={_f(p.cpu_usage)}% memory={_f(p.memory_usage)}% threads={p.thread_count} "
                             f"snapshot={p.timestamp}", 1) for p, host in (await session.execute(q)).all()]

    async def recent_incidents(query: str = "", server_id: str | None = None) -> list[EvidenceItem]:
        statement = select(Incident).where(Incident.organization_id == org_id)
        if server_id:
            statement = statement.where(Incident.server_id == server_id)
        if severity := re.search(r"\b(critical|high|medium|low)\b", query, re.I):
            statement = statement.where(Incident.severity == severity[0].lower())
        if re.search(r"\b(memory|ram)\b", query, re.I):
            statement = statement.where(or_(Incident.title.ilike("%memory%"),
                                            cast(Incident.affected_metrics, String).ilike("%memory%")))
        rows = (await session.scalars(statement.order_by(Incident.detected_at.desc(), Incident.id).limit(
            1 if re.search(r"\b(latest|last|most recent)\b", query, re.I) else 6
        ))).all()
        out = []
        for i in rows:
            d = (await session.execute(select(AIDiagnosis.summary).where(AIDiagnosis.incident_id == i.id)
                                       .order_by(AIDiagnosis.created_at.desc()).limit(1))).scalar_one_or_none()
            out.append(EvidenceItem("H", "incident", i.title, f"severity={i.severity} status={i.status} detected={i.detected_at} "
                                    f"metrics={[m['metric'] for m in i.affected_metrics]} resolution={i.resolution_notes or 'n/a'}"
                                    + (f" diagnosis={d[:300]}" if d else ""), 1))
        return out

    async def log_signatures(query: str, server_id: str | None = None) -> list[EvidenceItem]:
        statement = (
            select(LogEntry.event_signature, LogEntry.severity, func.sum(LogEntry.occurrences), func.max(LogEntry.message))
            .join(Server, Server.id == LogEntry.server_id)
            .where(Server.organization_id == org_id, LogEntry.severity.in_(("WARNING", "ERROR", "CRITICAL")))
        )
        if server_id:
            statement = statement.where(LogEntry.server_id == server_id)
        if re.search(r"\bmemory\b", query, re.I):
            statement = statement.where(or_(LogEntry.message.ilike("%memory%"), LogEntry.message.ilike("%oom%")))
        if re.search(r"\berror\b", query, re.I):
            statement = statement.where(LogEntry.severity.in_(("ERROR", "CRITICAL")))
        if re.search(r"\bwarning(?:s)?\b", query, re.I):
            statement = statement.where(LogEntry.severity == "WARNING")
        rows = (await session.execute(statement.group_by(LogEntry.event_signature, LogEntry.severity)
                                      .order_by(func.sum(LogEntry.occurrences).desc()).limit(6))).all()
        return [EvidenceItem("L", "log", f"{r[1]} {r[0]}", f"count={r[2]} sample={r[3][:300]}", 1) for r in rows]

    async def knowledge_search(query: str) -> list[EvidenceItem]:
        results, _, _ = await knowledge_service.search(session, c, org_id, query, "hybrid", 4)
        return [EvidenceItem("D", "document", r.citation(), r.chunk.text, 2) for r in results]

    tools = ToolRegistry([
        Tool("fleet_metrics", "latest metrics per server", fleet_metrics, {"query": str, "server_id": str}),
        Tool("top_processes", "top processes from the latest snapshot", top_processes, {"query": str, "server_id": str}),
        Tool("recent_incidents", "recent incidents with diagnoses", recent_incidents, {"query": str, "server_id": str}),
        Tool("log_signatures", "most frequent warning/error signatures", log_signatures, {"query": str, "server_id": str}),
        Tool("knowledge_search", "hybrid search over the knowledge base", knowledge_search, {"query": str}),
    ], max_calls=5)
    return Assistant(c.provider, tools, c.settings.context_token_budget)


def _f(v) -> str:
    return "n/a" if v is None else f"{float(v):.1f}"
