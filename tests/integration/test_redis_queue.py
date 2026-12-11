"""RedisTaskQueue against a real Redis. Set OPSMIND_TEST_REDIS_URL (e.g. redis://localhost:56379/15)."""

import os
import time

import pytest
from app.workers.queue import AI_QUEUE, QueueFull, RedisTaskQueue, Task

URL = os.environ.get("OPSMIND_TEST_REDIS_URL")
pytestmark = pytest.mark.skipif(not URL, reason="OPSMIND_TEST_REDIS_URL not set")


@pytest.fixture()
async def q():
    queue = RedisTaskQueue(URL, maxsize=50, visibility_timeout=0.5)
    await queue.r.flushdb()
    yield queue
    await queue.r.flushdb()
    await queue.close()


async def test_priority_named_queues_and_ack(q):
    await q.enqueue(Task("analyze_metrics", {"n": 1}, priority=2, queue="analyze:0"))
    await q.enqueue(Task("diagnose_incident", {"n": 2}, priority=3, queue=AI_QUEUE))
    await q.enqueue(Task("diagnose_incident", {"n": 3}, priority=0, queue=AI_QUEUE))
    stats = await q.stats()
    assert stats["queued"] == 3 and stats["queued:ai"] == 2 and stats["queued:analyze:0"] == 1
    t = await q.dequeue(timeout=1, queues=[AI_QUEUE])
    assert t.payload == {"n": 3}  # critical first
    assert (await q.stats())["inflight"] == 1
    await q.ack(t)
    assert (await q.stats())["inflight"] == 0
    t2 = await q.dequeue(timeout=1, queues=["analyze:0"])
    assert t2.kind == "analyze_metrics"  # ML worker never receives AI tasks


async def test_aging_prevents_starvation(q):
    old = Task("diagnose_incident", {"n": "old-low"}, priority=4, queue=AI_QUEUE)
    await q.r.zadd(q.key(AI_QUEUE), {old.to_json(): 4 * 60 + time.time() - 5 * 60})  # waited 5 minutes
    await q.enqueue(Task("diagnose_incident", {"n": "new-critical"}, priority=0, queue=AI_QUEUE))
    assert (await q.dequeue(timeout=1, queues=[AI_QUEUE])).payload["n"] == "old-low"


async def test_crash_recovery_retry_and_dead_letter(q):
    await q.enqueue(Task("index_document", {"d": 1}, queue=AI_QUEUE, key="k1"))
    t = await q.dequeue(timeout=1, queues=[AI_QUEUE])  # worker "crashes": never acks
    assert await q.dequeue(timeout=1, queues=[AI_QUEUE]) is None
    time.sleep(0.6)
    assert await q.requeue_expired() == 1  # visibility timeout passed -> back in its own queue
    t = await q.dequeue(timeout=1, queues=[AI_QUEUE])
    assert t.key == "k1"
    await q.retry_later(t, 0)
    t = await q.dequeue(timeout=1, queues=[AI_QUEUE])
    t.last_error = "boom"
    await q.dead_letter(t)
    s = await q.stats()
    assert s["dead"] == 1 and s["inflight"] == 0 and s["queued"] == 0
    assert (await q.dead_letters())[0].last_error == "boom"


async def test_backpressure(q):
    for i in range(50):
        await q.enqueue(Task("analyze_metrics", {"i": i}, queue="analyze:0"))
    with pytest.raises(QueueFull):
        await q.enqueue(Task("analyze_metrics", {}, queue="analyze:0"))
    await q.enqueue(Task("diagnose_incident", {}, queue=AI_QUEUE))  # bounded per queue


async def test_positive_retry_delay_and_owner_fencing(q):
    await q.enqueue(Task("index_document", {"doc": 1}, queue=AI_QUEUE))
    first = await q.dequeue(timeout=0)
    await q.retry_later(first, 0.15)
    assert (await q.stats())["delayed"] == 1
    assert await q.dequeue(timeout=0.04) is None
    second = await q.dequeue(timeout=0.5)
    assert second and second.id == first.id
    # Stale workers must not remove, retry, or dead-letter a new owner's delivery.
    await q.ack(first)
    await q.dead_letter(first)
    await q.retry_later(first, 0)
    assert not await q.renew(first)
    assert await q.renew(second)
    assert (await q.stats())["inflight"] == 1
    await q.ack(second)
    assert (await q.stats())["inflight"] == 0
