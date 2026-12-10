import collections

import pytest
from app.workers.main import resolve_queues
from app.workers.queue import AI_QUEUE, InMemoryTaskQueue, Task, queue_for, shard_for


def test_shard_assignment_is_stable_and_balanced():
    ids = [f"server-{i:04d}" for i in range(4000)]
    assert [shard_for(i, 4) for i in ids] == [shard_for(i, 4) for i in ids]  # deterministic (crc32, not hash())
    counts = collections.Counter(shard_for(i, 4) for i in ids)
    assert set(counts) == {0, 1, 2, 3} and max(counts.values()) / min(counts.values()) < 1.15
    assert shard_for("anything", 1) == 0


def test_queue_for_routes_kinds():
    assert queue_for("analyze_metrics", "s1", 1) == "analyze:0"
    assert queue_for("diagnose_incident") == AI_QUEUE == queue_for("index_document")
    assert queue_for("something_else") == "default"


def test_resolve_queues():
    assert resolve_queues({"analyze_metrics"}, 2, 4, "") == ["analyze:2"]
    assert resolve_queues({"analyze_metrics"}, None, 3, "") == ["analyze:0", "analyze:1", "analyze:2"]
    assert resolve_queues({"diagnose_incident", "index_document"}, None, 1, "") == [AI_QUEUE]
    assert resolve_queues(None, None, 1, "") == ["analyze:0", AI_QUEUE, "default"]
    assert resolve_queues(None, None, 1, "x,y") == ["x", "y"]
    with pytest.raises(SystemExit):
        resolve_queues({"analyze_metrics"}, 5, 2, "")


async def test_in_memory_named_queues_isolate_consumers():
    q = InMemoryTaskQueue()
    await q.enqueue(Task("analyze_metrics", {}, priority=2, queue="analyze:0"))
    await q.enqueue(Task("diagnose_incident", {}, priority=0, queue=AI_QUEUE))
    t = await q.dequeue(timeout=0.01, queues=["analyze:0"])
    assert t.kind == "analyze_metrics"  # the more urgent AI task is not visible to the ML worker
    assert await q.dequeue(timeout=0.01, queues=["analyze:0"]) is None
    assert (await q.dequeue(timeout=0.01)).kind == "diagnose_incident"  # no filter = all queues
