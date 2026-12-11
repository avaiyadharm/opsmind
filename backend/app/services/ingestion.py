"""Telemetry ingestion: validate -> idempotent insert -> update server state -> fan out.

Idempotency: (server_id, event_id) is UNIQUE and inserts use ON CONFLICT DO NOTHING, so
retransmitted batches (agent retries after a timeout) never create duplicates. The
response reports which ids were newly accepted vs duplicates; both are safe for the
agent to delete from its outbox.

Heavy work (ML scoring, incident creation) is *not* done here: a durable outbox row is inserted with the metrics so
ingestion latency stays low and independent of ML/LLM load.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.dialects import postgresql, sqlite
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.observability import metrics
from app.models import AnalysisOutbox, LogEntry, Metric, ProcessSnapshot, Server
from app.schemas.telemetry import LogLineIn, MetricEventIn
from app.services.events import Event, bus
from app.services.log_parsing import parse_line

log = logging.getLogger("opsmind.ingest")
PROCESS_SNAPSHOT_EVERY = timedelta(seconds=30)


def _insert(session: AsyncSession, model):
    dialect = session.bind.dialect.name if session.bind else "postgresql"
    return (postgresql.insert(model) if dialect == "postgresql" else sqlite.insert(model))


async def ingest_events(session: AsyncSession, server: Server, events: list[MetricEventIn],
                        traceparent: str | None = None) -> dict:
    events = sorted(events, key=lambda e: e.timestamp)  # late/out-of-order batches are ordered here
    ids = [e.event_id for e in events]
    unique: dict[str, MetricEventIn] = {}
    for event in events:
        unique.setdefault(event.event_id, event)
    new = []
    if unique:
        rows = [{
            "server_id": server.id, "event_id": e.event_id, "timestamp": e.timestamp, "cpu_usage": e.cpu_usage,
            "memory_usage": e.memory_usage, "disk_usage": e.disk_usage, "network_sent": e.network_sent_rate,
            "network_received": e.network_recv_rate, "load_average": e.load_avg_1, "process_count": e.process_count,
            "additional_metrics": _trim_details(e.details),
        } for e in unique.values()]
        stmt = _insert(session, Metric).values(rows).on_conflict_do_nothing(index_elements=["server_id", "event_id"])
        inserted = set((await session.scalars(stmt.returning(Metric.event_id))).all())
        new = [e for e in unique.values() if e.event_id in inserted]
    if new:
        # Refresh under the row lock after conflict resolution. Parallel requests
        # for one server must agree on its latest sample and snapshot cadence.
        server = (await session.scalars(select(Server).where(Server.id == server.id).with_for_update(key_share=True)
                                        .execution_options(populate_existing=True))).one()
        session.add(AnalysisOutbox(server_id=server.id, event_ids=[e.event_id for e in new], traceparent=traceparent))
        latest = new[-1]
        last_snap = server.latest.get("process_snapshot_at") if server.latest else None
        snap_due = last_snap is None or datetime.fromisoformat(last_snap) <= latest.timestamp - PROCESS_SNAPSHOT_EVERY
        if latest.processes and snap_due:
            session.add_all([ProcessSnapshot(
                server_id=server.id, timestamp=latest.timestamp, pid=p.pid, parent_pid=p.ppid, process_name=p.name,
                cpu_usage=p.cpu_percent, memory_usage=p.memory_percent, thread_count=p.num_threads, status=p.status,
                running_seconds=p.running_seconds) for p in latest.processes[:30]])
        for e in new:
            if e.logs:
                await ingest_logs(session, server, e.logs, e.timestamp, publish=False)

        now = datetime.now(UTC)
        was_offline = server.status != "online"
        server.last_seen = now
        server.status = "online"
        previous_time = (server.latest or {}).get("timestamp")
        if not previous_time or latest.timestamp >= datetime.fromisoformat(previous_time):
            server.latest = {
                **(server.latest or {}),
                "timestamp": latest.timestamp.isoformat(), "cpu": latest.cpu_usage, "memory": latest.memory_usage,
                "disk": latest.disk_usage, "net_sent": latest.network_sent_rate, "net_recv": latest.network_recv_rate,
                "load": latest.load_avg_1, "processes": latest.process_count,
                "cores": (latest.details.get("cpu") or {}).get("logical_cores"),
                "per_core": (latest.details.get("cpu") or {}).get("per_core"),
                **({"process_snapshot_at": latest.timestamp.isoformat()} if latest.processes and snap_due else {}),
            }
    await session.commit()
    metrics.inc("telemetry_events_ingested", len(new))
    metrics.inc("telemetry_events_duplicate", len(events) - len(new))

    if new:
        await bus.publish(Event("metrics.ingested", server.organization_id, {
            "server_id": server.id, "hostname": server.hostname,
            "points": [{"t": e.timestamp.isoformat(), "cpu": e.cpu_usage, "memory": e.memory_usage,
                        "disk": e.disk_usage, "net_sent": e.network_sent_rate, "net_recv": e.network_recv_rate,
                        "load": e.load_avg_1, "processes": e.process_count} for e in new]}, server.id))
        if was_offline:
            await bus.publish(Event("server.status", server.organization_id,
                                    {"server_id": server.id, "status": "online", "hostname": server.hostname}, server.id))
    return {"accepted": len(new), "duplicates": len(events) - len(new), "event_ids": ids}


async def ingest_logs(session: AsyncSession, server: Server, lines: list[LogLineIn], default_ts: datetime | None = None,
                      publish: bool = True) -> int:
    """Parse, redact, sign and collapse duplicate lines (same signature within a batch)."""
    collapsed: dict[str, LogEntry] = {}
    for ln in lines:
        p = parse_line(ln.message, ln.source, default_ts)
        key = f"{ln.source}|{p.signature}"
        if key in collapsed:
            collapsed[key].occurrences += 1
            continue
        collapsed[key] = LogEntry(server_id=server.id, timestamp=p.timestamp, severity=p.severity, source=ln.source[:255],
                                  message=p.message, event_signature=p.signature, occurrences=1,
                                  meta={"template": p.template[:500], **({"fields": p.structured} if p.structured else {})})
    session.add_all(collapsed.values())
    metrics.inc("logs_ingested", len(lines))
    if publish:
        await session.commit()
        await bus.publish(Event("log.ingested", server.organization_id, {"server_id": server.id, "count": len(collapsed)},
                                server.id))
    return len(collapsed)


def _trim_details(d: dict) -> dict:
    """Keep the JSON column bounded (partitions/interfaces can be large)."""
    out = dict(d)
    disk = dict(out.get("disk") or {})
    if isinstance(disk.get("partitions"), list):
        disk["partitions"] = disk["partitions"][:10]
    out["disk"] = disk
    return out
