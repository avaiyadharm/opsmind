"""Relay committed analysis batches to workers. The publication boundary permits duplicates."""

from __future__ import annotations

import asyncio
import logging
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, exists, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.core import tracing
from app.core.container import Container
from app.core.observability import metrics
from app.models import AIOutbox, AnalysisOutbox
from app.workers.queue import AI_QUEUE, Task, queue_for

log = logging.getLogger("opsmind.outbox")
PUBLICATION_RECHECK = timedelta(minutes=15)


async def dispatch(session: AsyncSession, c: Container, limit: int = 32) -> int:
    now = datetime.now(UTC)
    older = aliased(AnalysisOutbox)
    # Publish at most one unfinished batch per host. A broker can lose an
    # acknowledged write, so old publications remain eligible for redelivery.
    blocked = exists().where(
        older.server_id == AnalysisOutbox.server_id,
        older.id < AnalysisOutbox.id,
        older.completed_at.is_(None),
        older.failed_at.is_(None),
    )
    stmt = (
        select(AnalysisOutbox)
        .where(
            AnalysisOutbox.completed_at.is_(None),
            AnalysisOutbox.failed_at.is_(None),
            AnalysisOutbox.available_at <= now,
            or_(AnalysisOutbox.published_at.is_(None), AnalysisOutbox.published_at <= now - PUBLICATION_RECHECK),
            ~blocked,
        )
        .order_by(AnalysisOutbox.id)
        .limit(limit)
        .with_for_update(skip_locked=True)
    )
    if session.get_bind().dialect.name == "sqlite":
        # SQLite has a single writer and ignores FOR UPDATE. Take its writer lock
        # before selecting the batch so parallel dispatchers cannot claim the same work.
        await session.execute(update(AnalysisOutbox).where(AnalysisOutbox.id < 0).values(attempts=0))
    rows = (await session.scalars(stmt)).all()
    published = 0
    for item in rows:
        task = Task("analyze_metrics", {"outbox_id": item.id, "server_id": item.server_id, "event_ids": item.event_ids},
                    key=f"analysis-outbox:{item.id}", queue=queue_for("analyze_metrics", item.server_id, c.settings.analysis_shards))
        item.attempts += 1
        try:
            with tracing.span(c.tracer_provider, "analysis.publish", item.traceparent) as traceparent:
                if traceparent:
                    task.payload["traceparent"] = traceparent
                async with asyncio.timeout(2):
                    await c.queue.enqueue(task)
        except Exception as exc:
            item.last_error = type(exc).__name__
            item.available_at = now + timedelta(seconds=min(60, 2 ** min(item.attempts, 6)))
            metrics.inc("outbox_publish_failure")
            log.warning("Analysis batch %s deferred (%s)", item.id, item.last_error)
            break
        item.published_at, item.last_error = datetime.now(UTC), None
        published += 1
    await session.commit()
    return published


async def recover_memory_queue(session: AsyncSession) -> None:
    """A development queue starts empty after the process exits."""
    await session.execute(update(AnalysisOutbox).where(AnalysisOutbox.completed_at.is_(None), AnalysisOutbox.failed_at.is_(None))
                          .values(published_at=None, available_at=datetime.now(UTC)))
    await session.execute(update(AIOutbox).where(AIOutbox.completed_at.is_(None), AIOutbox.failed_at.is_(None))
                          .values(published_at=None, available_at=datetime.now(UTC)))
    await session.commit()


async def cleanup(session: AsyncSession, c: Container) -> None:
    cutoff = datetime.now(UTC) - timedelta(days=max(1, c.settings.metrics_retention_days))
    for model in (AnalysisOutbox, AIOutbox):
        await _cleanup_model(session, model, cutoff)


async def _cleanup_model(session, model, cutoff):
    for column in (model.completed_at, model.failed_at):
        for _ in range(8):
            ids = select(model.id).where(column < cutoff).order_by(column).limit(1000)
            removed = await session.execute(delete(model).where(model.id.in_(ids)))
            await session.commit()
            if removed.rowcount != 1000:
                break


async def mark_failed(session: AsyncSession, outbox_id: int, error: str) -> None:
    await session.execute(
        update(AnalysisOutbox)
        .where(AnalysisOutbox.id == outbox_id, AnalysisOutbox.completed_at.is_(None), AnalysisOutbox.failed_at.is_(None))
        .values(failed_at=datetime.now(UTC), last_error=error[:120])
    )
    await session.commit()


async def dispatch_ai(session: AsyncSession, c: Container, limit: int = 32) -> int:
    now = datetime.now(UTC)
    if session.get_bind().dialect.name == "sqlite":
        await session.execute(update(AIOutbox).where(AIOutbox.id == "").values(attempts=0))
    rows = (await session.scalars(select(AIOutbox).where(
        AIOutbox.completed_at.is_(None), AIOutbox.failed_at.is_(None), AIOutbox.available_at <= now,
        or_(AIOutbox.published_at.is_(None), AIOutbox.published_at <= now - PUBLICATION_RECHECK),
    ).order_by(AIOutbox.available_at, AIOutbox.id).limit(limit).with_for_update(skip_locked=True))).all()
    published = 0
    for row in rows:
        task = Task(row.kind, {"ai_outbox_id": row.id}, priority=row.priority, key=f"ai-outbox:{row.id}", queue=AI_QUEUE)
        row.attempts += 1
        try:
            async with asyncio.timeout(2):
                await c.queue.enqueue(task)
        except Exception as exc:
            row.last_error = type(exc).__name__
            row.available_at = now + timedelta(seconds=min(60, 2 ** min(row.attempts, 6)))
            metrics.inc("outbox_publish_failure")
            break
        row.published_at = datetime.now(UTC)
        row.last_error = None
        published += 1
    await session.commit()
    return published
