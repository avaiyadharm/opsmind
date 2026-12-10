"""Telemetry ingestion: validate -> idempotent insert -> update server state -> fan out.

Idempotency: ``metrics.event_id`` is UNIQUE and inserts use ON CONFLICT DO NOTHING, so
retransmitted batches (agent retries after a timeout) never create duplicates. The
response reports which ids were newly accepted vs duplicates; both are safe for the
agent to delete from its outbox.

Heavy work (ML scoring, incident creation) is *not* done here: a task is enqueued so
ingestion latency stays low and independent of ML/LLM load.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.dialects import postgresql, sqlite
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.observability import metrics
from app.models import LogEntry, Metric, ProcessSnapshot, Server
from app.schemas.telemetry import LogLineIn, MetricEventIn
from app.services.events import Event, bus
from app.services.log_parsing import parse_line
from app.workers.queue import QueueFull, Task, TaskQueue, queue_for

log = logging.getLogger("opsmind.ingest")
PROCESS_SNAPSHOT_EVERY = timedelta(seconds=30)


def _insert(session: AsyncSession, model):
    dialect = session.bind.dialect.name if session.bind else "postgresql"
    return (postgresql.insert(model) if dialect == "postgresql" else sqlite.insert(model))


async def ingest_events(session: AsyncSession, server: Server, events: list[MetricEventIn], queue: TaskQueue) -> dict:
    events = sorted(events, key=lambda e: e.timestamp)  # late/out-of-order batches are ordered here
    ids = [e.event_id for e in events]
    existing = set((await session.execute(select(Metric.event_id).where(Metric.event_id.in_(ids)))).scalars())
    new = [e for e in events if e.event_id not in existing]
    if new:
        rows = [{
            "server_id": server.id, "event_id": e.event_id, "timestamp": e.timestamp, "cpu_usage": e.cpu_usage,
            "memory_usage": e.memory_usage, "disk_usage": e.disk_usage, "network_sent": e.network_sent_rate,
            "network_received": e.network_recv_rate, "load_average": e.load_avg_1, "process_count": e.process_count,
            "additional_metrics": _trim_details(e.details),
        } for e in new]
        stmt = _insert(session, Metric).values(rows).on_conflict_do_nothing(index_elements=["event_id"])
        await session.execute(stmt)  # race-safe even if two requests carry the same id concurrently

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
        try:
            await queue.enqueue(Task("analyze_metrics", {"server_id": server.id, "event_ids": [e.event_id for e in new]},
                                     priority=2, key=f"analyze:{new[-1].event_id}",
                                     queue=queue_for("analyze_metrics", server.id, get_settings().analysis_shards)))
        except QueueFull:
            # Backpressure: telemetry is stored; analysis is skipped for this batch and counted.
            metrics.inc("analysis_dropped_backpressure")
            log.warning("analysis queue full; skipped analysis for %d events", len(new))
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
