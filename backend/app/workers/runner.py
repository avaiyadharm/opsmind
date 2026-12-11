"""Worker pool: consumes tasks, runs handlers idempotently, retries with backoff, dead-letters.

Handlers:   analyze_metrics | diagnose_incident | index_document
Periodic:   heartbeat check (15 s) | queue reaper (30 s) | retention (1 h)

Runs in-process (development) or as separate processes (`python -m app.workers.main`).
"""

from __future__ import annotations

import asyncio
import logging
import random
import time
from collections.abc import Awaitable, Callable
from contextlib import suppress
from datetime import UTC, datetime

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError

from app.core import tracing
from app.core.container import Container
from app.core.observability import metrics
from app.database.session import get_sessionmaker
from app.models import AIOutbox, AnalysisOutbox, Incident, KnowledgeDocument, TaskRecord
from app.services import analysis_service, diagnosis_service, knowledge_service
from app.workers import outbox
from app.workers.queue import InMemoryTaskQueue, RedisTaskQueue, Task

log = logging.getLogger("opsmind.worker")


async def _analyze(session, c: Container, p: dict) -> None:
    if "outbox_id" not in p:  # jobs published before migration 0004
        await analysis_service.analyze_metrics(session, c, p["server_id"], p["event_ids"])
        return
    # This update locks a single batch, including on SQLite. Completion, metric
    # scores and incident edits become durable together when analysis commits.
    claim = (update(AnalysisOutbox).where(AnalysisOutbox.id == p["outbox_id"],
                                          AnalysisOutbox.server_id == p["server_id"],
                                          AnalysisOutbox.completed_at.is_(None),
                                          AnalysisOutbox.failed_at.is_(None))
             .values(completed_at=datetime.now(UTC)).returning(AnalysisOutbox.event_ids))
    ids = (await session.execute(claim)).scalar_one_or_none()
    if ids is not None:
        try:
            with tracing.span(c.tracer_provider, "analysis.process", p.get("traceparent")):
                await analysis_service.analyze_metrics(session, c, p["server_id"], ids)
            await session.commit()  # includes empty batches after telemetry retention
        except BaseException:
            analysis_service.reset_host(c, p["server_id"])
            raise


async def _diagnose(session, c: Container, p: dict) -> None:
    await diagnosis_service.diagnose(session, c, p["incident_id"])


async def _index(session, c: Container, p: dict) -> None:
    await knowledge_service.index_document(session, c, p["document_id"])


async def _run_durable_ai(session, c: Container, task: Task) -> None:
    claim = (update(AIOutbox).where(AIOutbox.id == task.payload["ai_outbox_id"],
                                    AIOutbox.kind == task.kind,
                                    AIOutbox.completed_at.is_(None), AIOutbox.failed_at.is_(None))
             .values(completed_at=datetime.now(UTC)).returning(AIOutbox.resource_id))
    resource = (await session.execute(claim)).scalar_one_or_none()
    if resource is not None:
        if task.kind == "index_document":
            await knowledge_service.index_document(session, c, resource, durable=True)
        elif await session.get(Incident, resource) is not None:
            await diagnosis_service.diagnose(session, c, resource)
    await session.commit()


async def _fail_durable_ai(session, task: Task, error: str) -> None:
    result = await session.execute(update(AIOutbox).where(
        AIOutbox.id == task.payload["ai_outbox_id"], AIOutbox.kind == task.kind,
        AIOutbox.completed_at.is_(None), AIOutbox.failed_at.is_(None),
    ).values(failed_at=datetime.now(UTC), last_error=error[:120]).returning(AIOutbox.resource_id))
    resource = result.scalar_one_or_none()
    if resource is not None and task.kind == "index_document":
        await session.execute(update(KnowledgeDocument).where(
            KnowledgeDocument.id == resource, KnowledgeDocument.processing_status != "indexed",
        ).values(processing_status="failed", error=error))
    await session.commit()


HANDLERS: dict[str, Callable[..., Awaitable[None]]] = {
    "analyze_metrics": _analyze, "diagnose_incident": _diagnose, "index_document": _index}
# analysis is stateful per server (sliding windows): it must not be re-ordered across workers
SERIAL_KINDS = {"analyze_metrics"}


class WorkerPool:
    def __init__(self, c: Container, concurrency: int = 2, kinds: set[str] | None = None,
                 queues: list[str] | None = None) -> None:
        self.c, self.concurrency = c, concurrency
        self.kinds = kinds or set(HANDLERS)
        self.queues = queues  # None = every queue (single-process development mode)
        self.stop = asyncio.Event()
        self._serial = asyncio.Lock()
        self.last_beat = time.time()

    async def _already_done(self, key: str) -> bool:
        async with get_sessionmaker()() as s:
            return (await s.execute(select(TaskRecord.id).where(TaskRecord.task_key == key,
                                                                TaskRecord.status == "done"))).first() is not None

    async def _record(self, task: Task, status: str, error: str | None = None) -> None:
        async with get_sessionmaker()() as s:
            rec = (await s.execute(select(TaskRecord).where(TaskRecord.task_key == task.key))).scalar_one_or_none()
            if rec is None:
                s.add(TaskRecord(task_key=task.key, kind=task.kind, status=status, attempts=task.attempts, error=error,
                                 payload=task.payload if status != "done" else {}))
            else:
                rec.status, rec.attempts, rec.error = status, task.attempts, error
            try:
                await s.commit()
            except IntegrityError:
                await s.rollback()

    async def handle(self, task: Task) -> None:
        durable_ai = "ai_outbox_id" in task.payload and task.kind in {"index_document", "diagnose_incident"}
        if task.key and not durable_ai and task.kind != "analyze_metrics" and await self._already_done(task.key):  # idempotency under at-least-once delivery
            await self.c.queue.ack(task)
            metrics.inc("tasks_skipped_duplicate", kind=task.kind)
            return
        handler = HANDLERS.get(task.kind)
        if handler is None:
            await self.c.queue.dead_letter(task)
            return
        t0 = time.perf_counter()
        try:
            async with get_sessionmaker()() as session:
                if durable_ai:
                    await _run_durable_ai(session, self.c, task)
                elif task.kind in SERIAL_KINDS:
                    async with self._serial:
                        await handler(session, self.c, task.payload)
                else:
                    await handler(session, self.c, task.payload)
            await self.c.queue.ack(task)
            if not durable_ai and task.kind != "analyze_metrics":  # high-volume idempotent-by-design tasks skip the ledger
                await self._record(task, "done")
            metrics.inc("tasks_processed", kind=task.kind)
        except Exception as exc:
            task.attempts += 1
            task.last_error = f"{type(exc).__name__}: {exc}"[:500]
            metrics.inc("tasks_failed", kind=task.kind)
            if task.attempts > self.c.settings.task_max_retries:
                log.error("task %s %s dead-lettered after %d attempts: %s", task.kind, task.key, task.attempts, task.last_error)
                if task.kind == "analyze_metrics" and "outbox_id" in task.payload:
                    async with get_sessionmaker()() as session:
                        await outbox.mark_failed(session, task.payload["outbox_id"], type(exc).__name__)
                if durable_ai:
                    async with get_sessionmaker()() as session:
                        await _fail_durable_ai(session, task, task.last_error)
                await self.c.queue.dead_letter(task)
                if not durable_ai:
                    await self._record(task, "dead", task.last_error)
            else:
                delay = random.uniform(0, min(60, 2 ** task.attempts))  # backoff with full jitter
                log.warning("task %s failed (attempt %d), retry in %.1fs: %s", task.kind, task.attempts, delay, task.last_error)
                await self.c.queue.retry_later(task, delay)
        finally:
            metrics.observe("task_seconds", time.perf_counter() - t0, kind=task.kind)

    async def _renew_lease(self, queue: RedisTaskQueue, task: Task) -> None:
        while True:
            await asyncio.sleep(queue.vt / 3)
            try:
                if not await queue.renew(task):
                    return
                self.last_beat = time.time()
            except Exception as exc:
                log.warning("Lease renewal failed (%s)", type(exc).__name__)

    async def _consumer(self, i: int) -> None:
        while not self.stop.is_set():
            self.last_beat = time.time()
            try:
                task = await self.c.queue.dequeue(timeout=1.0, queues=self.queues)
            except Exception as exc:  # Redis unavailable -> back off, keep the worker alive
                log.warning("dequeue failed: %s", exc)
                await asyncio.sleep(2)
                continue
            if task is None:
                continue
            if task.kind not in self.kinds:  # routing mismatch (misconfigured --queues): hand it back
                log.warning("task kind %s not handled by this worker; requeueing", task.kind)
                await self.c.queue.retry_later(task, 1.0)
                continue
            lease = (asyncio.create_task(self._renew_lease(self.c.queue, task))
                     if isinstance(self.c.queue, RedisTaskQueue) else None)
            try:
                await self.handle(task)
            except Exception:
                log.exception("Worker handoff failed; visibility recovery will retry the task")
            finally:
                if lease:
                    lease.cancel()
                    with suppress(asyncio.CancelledError):
                        await lease

    async def _periodic(self, name: str, every: float, fn) -> None:
        while not self.stop.is_set():
            try:
                await asyncio.wait_for(self.stop.wait(), timeout=every)
                return
            except TimeoutError:
                pass
            try:
                async with get_sessionmaker()() as s:
                    await fn(s, self.c)
                stats = await self.c.queue.stats()
                for k, v in stats.items():
                    metrics.set("queue_depth", v, state=k)
            except Exception as exc:
                log.warning("periodic %s failed: %s", name, exc)

    async def _dispatch(self, relay) -> None:
        while not self.stop.is_set():
            try:
                async with get_sessionmaker()() as session:
                    sent = await relay(session, self.c)
            except Exception:
                log.exception("Outbox dispatch failed")
                sent = 0
            if not sent:
                try:
                    await asyncio.wait_for(self.stop.wait(), timeout=0.25)
                except TimeoutError:
                    pass

    async def _relay_outboxes(self) -> None:
        if isinstance(self.c.queue, InMemoryTaskQueue):
            async with get_sessionmaker()() as session:
                await outbox.recover_memory_queue(session)
        relays = []
        if "analyze_metrics" in self.kinds:
            relays.append(self._dispatch(outbox.dispatch))
        if self.kinds & {"index_document", "diagnose_incident"}:
            relays.append(self._dispatch(outbox.dispatch_ai))
        await asyncio.gather(*relays)

    def start(self, periodic: bool = True) -> list[asyncio.Task]:
        tasks = [asyncio.create_task(self._consumer(i), name=f"worker-{i}") for i in range(self.concurrency)]
        tasks.append(asyncio.create_task(self._relay_outboxes(), name="outbox-relay"))
        if periodic:
            tasks += [
                asyncio.create_task(self._periodic("heartbeats", 15, analysis_service.check_heartbeats)),
                asyncio.create_task(self._periodic("reaper", 30, lambda s, c: c.queue.requeue_expired())),
                asyncio.create_task(self._periodic("outbox-cleanup", 60, outbox.cleanup)),
                asyncio.create_task(self._periodic("retention", 3600, analysis_service.apply_retention)),
            ]
        return tasks
