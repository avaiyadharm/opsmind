from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock

import pytest
from app.database.session import get_sessionmaker
from app.models import AnalysisOutbox, Incident, Metric, Server
from app.services import analysis_service, ingestion
from app.workers.outbox import dispatch
from app.workers.queue import QueueFull
from app.workers.runner import WorkerPool
from sqlalchemy import func, select

from backend.tests.helpers import register_agent, register_and_login
from backend.tests.test_ingestion import event


async def enroll(client):
    await register_and_login(client)
    return await register_agent(client)


async def test_publication_outage_and_ambiguous_ack(app_ctx, monkeypatch):
    app, client = app_ctx
    _, headers = await enroll(client)
    c = app.state.container
    ts = datetime.now(UTC) - timedelta(minutes=10)
    batch = [event(ts + timedelta(seconds=5*i), cpu=20 if i < 45 else 99) for i in range(55)]
    real_enqueue = c.queue.enqueue
    monkeypatch.setattr(c.queue, "enqueue", AsyncMock(side_effect=QueueFull()))
    response = await client.post("/api/v1/metrics/batch", headers=headers, json={"events": batch + batch[-1:]})
    assert response.json()["accepted"] == 55 and response.json()["duplicates"] == 1
    async with get_sessionmaker()() as session:
        assert await dispatch(session, c) == 0
        item = (await session.scalars(select(AnalysisOutbox))).one()
        assert item.attempts == 1 and item.published_at is None and item.last_error == "QueueFull"
        item.available_at = ts
        await session.commit()
        monkeypatch.setattr(c.queue, "enqueue", real_enqueue)
        # Broker accepted the task, but the dispatcher died before committing its receipt.
        with monkeypatch.context() as m:
            m.setattr(session, "commit", AsyncMock(side_effect=RuntimeError("lost receipt")))
            with pytest.raises(RuntimeError, match="lost receipt"):
                await dispatch(session, c)
        await session.rollback()
        assert await dispatch(session, c) == 1
    first, second = await c.queue.dequeue(), await c.queue.dequeue()
    assert first.key == second.key
    pool = WorkerPool(c)
    await pool.handle(first)
    async with get_sessionmaker()() as session:
        count = (await session.scalars(select(Incident.occurrence_count))).one()
        assert count > 0 and (await session.scalars(select(AnalysisOutbox.completed_at))).one()
    # An independent consumer with cold process state receives the duplicate.
    analysis_service.reset_host(c, first.payload["server_id"])
    await WorkerPool(c).handle(second)
    async with get_sessionmaker()() as session:
        assert (await session.scalars(select(Incident.occurrence_count))).one() == count


async def test_rollback_leaves_neither_metrics_nor_outbox(app_ctx, monkeypatch):
    from app.schemas.telemetry import MetricEventIn

    _, client = app_ctx
    reg, _ = await enroll(client)
    async with get_sessionmaker()() as session:
        server = await session.get(Server, reg["server_id"])
        monkeypatch.setattr(session, "commit", AsyncMock(side_effect=RuntimeError("interrupted")))
        with pytest.raises(RuntimeError, match="interrupted"):
            await ingestion.ingest_events(session, server, [MetricEventIn.model_validate(event())])
        await session.rollback()
        for model in (Metric, AnalysisOutbox):
            assert await session.scalar(select(func.count()).select_from(model)) == 0


async def test_event_ids_scoped_to_server_and_no_future_warmup(app_ctx, monkeypatch):
    app, client = app_ctx
    reg, headers = await enroll(client)
    _, other = await register_agent(client, machine_id="machine-other", hostname="other")
    now = datetime.now(UTC) - timedelta(minutes=5)
    past, target, future, foreign = [event(now + timedelta(seconds=i*5), cpu=i) for i in range(4)]
    for auth, events in [(headers, [past, target, future]), (other, [target, foreign])]:
        result = await client.post("/api/v1/metrics/batch", headers=auth, json={"events": events})
        assert result.json()["accepted"] == len(events)
    seen = []
    c = app.state.container
    monkeypatch.setattr(c.detector, "observe", lambda server, row: seen.append(row["cpu_usage"]))
    async with get_sessionmaker()() as session:
        await analysis_service.analyze_metrics(session, c, reg["server_id"], [target["event_id"], foreign["event_id"]])
    assert seen == [0, 1]


async def test_lost_publication_retried_before_later_batches(app_ctx):
    from app.workers.outbox import PUBLICATION_RECHECK

    app, client = app_ctx
    _, headers = await enroll(client)
    c = app.state.container
    for _ in range(2):
        r = await client.post("/api/v1/metrics/batch", headers=headers, json={"events": [event()]})
        assert r.json()["accepted"] == 1
    async with get_sessionmaker()() as session:
        assert await dispatch(session, c) == 1
        lost = await c.queue.dequeue()
        assert await dispatch(session, c) == 0
        first = await session.get(AnalysisOutbox, lost.payload["outbox_id"])
        first.published_at = datetime.now(UTC) - PUBLICATION_RECHECK - timedelta(seconds=1)
        await session.commit()
        assert await dispatch(session, c) == 1
    retry = await c.queue.dequeue()
    assert retry.key == lost.key
    await WorkerPool(c).handle(retry)
    async with get_sessionmaker()() as session:
        assert await dispatch(session, c) == 1
    assert (await c.queue.dequeue()).key != retry.key


async def test_queue_status_is_scoped_to_the_callers_organization(app_ctx):
    from backend.tests.helpers import auth

    _, client = app_ctx
    owner = auth(await register_and_login(client))
    _, agent = await register_agent(client)
    resp = await client.post("/api/v1/metrics/batch", headers=agent, json={"events": [event()]})
    assert resp.json()["accepted"] == 1
    outsider = auth(await register_and_login(client, "other@example.com", "Org B"))
    path = "/api/v1/system/queue"
    assert (await client.get(path, headers=owner)).json()["stats"]["outstanding"] == 1
    assert (await client.get(path, headers=outsider)).json()["stats"]["outstanding"] == 0


async def test_trace_crosses_durable_boundary_and_worker(app_ctx):
    pytest.importorskip("opentelemetry.sdk.trace")
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import SimpleSpanProcessor
    from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

    app, client = app_ctx
    _, agent = await enroll(client)
    c = app.state.container
    exporter = InMemorySpanExporter()
    api_provider, worker_provider = TracerProvider(), TracerProvider()
    for provider in (api_provider, worker_provider):
        provider.add_span_processor(SimpleSpanProcessor(exporter))
    c.tracer_provider = api_provider
    request = await client.post("/api/v1/metrics/batch", headers=agent, json={"events": [event()]})
    assert request.status_code == 200
    c.tracer_provider = worker_provider
    async with get_sessionmaker()() as session:
        assert await dispatch(session, c) == 1
    await WorkerPool(c).handle(await c.queue.dequeue())
    spans = exporter.get_finished_spans()
    assert [span.name for span in spans] == ["telemetry.ingest", "analysis.publish", "analysis.process"]
    assert len({span.context.trace_id for span in spans}) == 1
    assert spans[1].parent.span_id == spans[0].context.span_id
    assert spans[2].parent.span_id == spans[1].context.span_id
    assert not any(span.attributes for span in spans)
    api_provider.shutdown()
    worker_provider.shutdown()


async def test_outbox_pruning_keeps_unfinished_and_recent_batches(app_ctx):
    from app.workers.outbox import cleanup

    app, client = app_ctx
    reg, _ = await enroll(client)
    now = datetime.now(UTC)
    old = now - timedelta(days=999)
    async with get_sessionmaker()() as session:
        session.add_all([
            AnalysisOutbox(server_id=reg["server_id"], event_ids=["completed"], completed_at=old),
            AnalysisOutbox(server_id=reg["server_id"], event_ids=["failed"], failed_at=old),
            AnalysisOutbox(server_id=reg["server_id"], event_ids=["recent"], completed_at=now),
            AnalysisOutbox(server_id=reg["server_id"], event_ids=["pending"], created_at=old),
        ])
        await session.commit()
        await cleanup(session, app.state.container)
        retained = (await session.scalars(select(AnalysisOutbox.event_ids))).all()
        assert {row[0] for row in retained} == {"recent", "pending"}
