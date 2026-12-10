"""Time-bucketed aggregation (portable across PostgreSQL and SQLite)."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import Integer, cast, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Metric

COLUMNS = {"cpu": Metric.cpu_usage, "memory": Metric.memory_usage, "disk": Metric.disk_usage,
           "net_sent": Metric.network_sent, "net_recv": Metric.network_received, "load": Metric.load_average,
           "processes": Metric.process_count, "anomaly_score": Metric.anomaly_score}


def bucket_expr(session: AsyncSession, seconds: int):
    if session.bind.dialect.name == "postgresql":
        # equivalent to TimescaleDB time_bucket(); uses the (server_id, timestamp) index for the range scan
        return func.floor(func.extract("epoch", Metric.timestamp) / seconds) * seconds
    return (cast(func.strftime("%s", Metric.timestamp), Integer) // seconds) * seconds  # floor division


def auto_bucket(start: datetime, end: datetime, max_points: int = 400) -> int:
    span = max(1.0, (end - start).total_seconds())
    for b in (5, 10, 15, 30, 60, 120, 300, 600, 900, 1800, 3600, 7200, 21600, 86400):
        if span / b <= max_points:
            return b
    return 86400


async def aggregate(session: AsyncSession, server_ids: list[str], start: datetime, end: datetime, bucket: int,
                    agg: str = "avg") -> list[dict]:
    fn: Any = {"avg": func.avg, "max": func.max, "min": func.min}[agg]
    b = bucket_expr(session, bucket).label("b")
    q = (select(b, *[fn(c).label(k) for k, c in COLUMNS.items()], func.max(cast(Metric.is_anomaly, Integer)).label("anomaly"))
         .where(Metric.server_id.in_(server_ids), Metric.timestamp.between(start, end)).group_by(b).order_by(b))
    rows = (await session.execute(q)).mappings().all()
    return [{"t": datetime.fromtimestamp(float(r["b"]), tz=UTC).isoformat(),
             **{k: (round(float(r[k]), 3) if r[k] is not None else None) for k in COLUMNS},
             "anomaly": bool(r["anomaly"]) if r["anomaly"] is not None else None} for r in rows]
