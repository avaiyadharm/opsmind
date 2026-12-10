"""Priority task queues with retries + dead-letter handling.

Delivery guarantee: **at-least-once**. A task is removed from the queue when a worker
takes it and is tracked as in-flight with a visibility deadline; if the worker
crashes the reaper re-queues it. Handlers must therefore be idempotent — every task
has a ``key`` and completed keys are recorded in ``task_records`` (see runner).

Priority: 0 = critical … 4 = informational. Aging: the effective sort key is
``priority * AGING_SECONDS + enqueue_time`` — a task waiting AGING_SECONDS longer
overtakes one a level more urgent, so low priorities cannot starve.
"""

from __future__ import annotations

import abc
import asyncio
import json
import time
import uuid
from dataclasses import asdict, dataclass, field
from typing import Any

from app.core.structures import AgingPriorityQueue

AGING_SECONDS = 60.0


class QueueFull(Exception):
    pass


AI_QUEUE = "ai"
AI_KINDS = {"diagnose_incident", "index_document"}


def shard_for(server_id: str, shards: int) -> int:
    """Stable shard assignment. zlib.crc32 is identical in every process (unlike hash(),
    which is randomised per interpreter), so a server always maps to the same ML worker."""
    import zlib

    return zlib.crc32(server_id.encode()) % max(1, shards)


def queue_for(kind: str, server_id: str | None = None, shards: int = 1) -> str:
    if kind == "analyze_metrics":
        return f"analyze:{shard_for(server_id or '', shards)}"
    if kind in AI_KINDS:
        return AI_QUEUE
    return "default"


@dataclass
class Task:
    kind: str
    payload: dict[str, Any]
    priority: int = 2
    key: str = ""
    queue: str = "default"
    attempts: int = 0
    id: str = field(default_factory=lambda: uuid.uuid4().hex)
    enqueued_at: float = field(default_factory=time.time)
    last_error: str | None = None

    def to_json(self) -> str:
        return json.dumps(asdict(self), default=str)

    @classmethod
    def from_json(cls, s: str | bytes) -> Task:
        return cls(**json.loads(s))


class TaskQueue(abc.ABC):
    @abc.abstractmethod
    async def enqueue(self, task: Task) -> None: ...

    @abc.abstractmethod
    async def dequeue(self, timeout: float = 1.0, queues: list[str] | None = None) -> Task | None:
        """Take the most urgent task from ``queues`` (all queues when None)."""

    @abc.abstractmethod
    async def ack(self, task: Task) -> None: ...

    @abc.abstractmethod
    async def retry_later(self, task: Task, delay: float) -> None: ...

    @abc.abstractmethod
    async def dead_letter(self, task: Task) -> None: ...

    @abc.abstractmethod
    async def stats(self) -> dict[str, int]: ...

    async def requeue_expired(self) -> int:
        return 0

    async def dead_letters(self, limit: int = 50) -> list[Task]:
        return []

    async def close(self) -> None:
        pass


class InMemoryTaskQueue(TaskQueue):
    """Single-process queue (development / tests). Bounded -> backpressure via QueueFull."""

    def __init__(self, maxsize: int = 10_000) -> None:
        self.maxsize = maxsize
        self._pqs: dict[str, AgingPriorityQueue[Task]] = {}
        self._cond = asyncio.Condition()
        self._inflight: dict[str, Task] = {}
        self._dlq: list[Task] = []
        self._delayed: set[asyncio.Task] = set()

    def _size(self) -> int:
        return sum(len(q) for q in self._pqs.values())

    def _pick(self, queues: list[str] | None) -> AgingPriorityQueue[Task] | None:
        names = [q for q in (queues or list(self._pqs)) if len(self._pqs.get(q, ()))]
        if not names:
            return None
        # most urgent head across the requested queues (heap entries compare by (key, fifo))
        return min((self._pqs[n] for n in names), key=lambda q: q._heap[0][:2])

    async def enqueue(self, task: Task) -> None:
        async with self._cond:
            if self._size() >= self.maxsize:
                raise QueueFull(f"queue full ({self.maxsize})")
            pq = self._pqs.setdefault(task.queue, AgingPriorityQueue(aging_rate=1 / AGING_SECONDS, clock=time.time))
            pq.push(task, task.priority)
            self._cond.notify_all()

    async def dequeue(self, timeout: float = 1.0, queues: list[str] | None = None) -> Task | None:
        loop = asyncio.get_running_loop()
        deadline = loop.time() + timeout
        async with self._cond:
            while (pq := self._pick(queues)) is None:
                remaining = deadline - loop.time()
                if remaining <= 0:
                    return None
                try:
                    await asyncio.wait_for(self._cond.wait(), remaining)
                except TimeoutError:
                    return None
            task = pq.pop()
            self._inflight[task.id] = task
            return task

    async def ack(self, task: Task) -> None:
        self._inflight.pop(task.id, None)

    async def retry_later(self, task: Task, delay: float) -> None:
        self._inflight.pop(task.id, None)

        async def _later() -> None:
            await asyncio.sleep(delay)
            await self.enqueue(task)

        t = asyncio.create_task(_later())
        self._delayed.add(t)
        t.add_done_callback(self._delayed.discard)

    async def dead_letter(self, task: Task) -> None:
        self._inflight.pop(task.id, None)
        self._dlq.append(task)
        del self._dlq[:-1000]

    async def stats(self) -> dict[str, int]:
        return {"queued": self._size(), "inflight": len(self._inflight), "dead": len(self._dlq),
                "delayed": len(self._delayed), **{f"queued:{k}": len(v) for k, v in self._pqs.items() if len(v)}}

    async def dead_letters(self, limit: int = 50) -> list[Task]:
        return self._dlq[-limit:]


class RedisTaskQueue(TaskQueue):
    """Redis implementation shared by API + worker processes.

    opsmind:q[:name]   ZSET per named queue (default, ai, analyze:<shard>); member=task json,
                       score=priority*AGING + enqueue_ts  (BZPOPMIN over several keys is atomic)
    opsmind:inflight   ZSET  member=task json, score=visibility deadline
    opsmind:dlq        LIST  dead-lettered task json (capped)
    """

    def __init__(self, url: str, maxsize: int = 100_000, visibility_timeout: float = 300.0) -> None:
        import redis.asyncio as aioredis

        self.r = aioredis.from_url(url, decode_responses=True)
        self.maxsize, self.vt = maxsize, visibility_timeout
        self.INF, self.DLQ, self.KNOWN = "opsmind:inflight", "opsmind:dlq", "opsmind:queues"

    @staticmethod
    def key(queue: str) -> str:
        return "opsmind:q" if queue == "default" else f"opsmind:q:{queue}"

    async def enqueue(self, task: Task) -> None:
        k = self.key(task.queue)
        if await self.r.zcard(k) >= self.maxsize:
            raise QueueFull(f"redis queue {task.queue} full")
        pipe = self.r.pipeline()
        pipe.sadd(self.KNOWN, task.queue)
        pipe.zadd(k, {task.to_json(): task.priority * AGING_SECONDS + time.time()})
        await pipe.execute()

    async def dequeue(self, timeout: float = 1.0, queues: list[str] | None = None) -> Task | None:
        names = queues or sorted(await self.r.smembers(self.KNOWN)) or ["default"]
        res = await self.r.bzpopmin([self.key(q) for q in names], timeout=max(1, int(timeout)))
        if not res:
            return None
        _, member, _ = res
        await self.r.zadd(self.INF, {member: time.time() + self.vt})
        task = Task.from_json(member)
        task._raw = member  # type: ignore[attr-defined]
        return task

    async def ack(self, task: Task) -> None:
        await self.r.zrem(self.INF, getattr(task, "_raw", task.to_json()))

    async def retry_later(self, task: Task, delay: float) -> None:
        raw = getattr(task, "_raw", None)
        pipe = self.r.pipeline()
        if raw:
            pipe.zrem(self.INF, raw)
        # delayed retry == enqueue with a future score
        pipe.zadd(self.key(task.queue), {task.to_json(): task.priority * AGING_SECONDS + time.time() + delay})
        await pipe.execute()

    async def dead_letter(self, task: Task) -> None:
        raw = getattr(task, "_raw", None)
        pipe = self.r.pipeline()
        if raw:
            pipe.zrem(self.INF, raw)
        pipe.lpush(self.DLQ, task.to_json())
        pipe.ltrim(self.DLQ, 0, 999)
        await pipe.execute()

    async def requeue_expired(self) -> int:
        """Crash recovery: tasks whose visibility deadline passed go back to the queue."""
        expired = await self.r.zrangebyscore(self.INF, 0, time.time())
        n = 0
        for raw in expired:
            if await self.r.zrem(self.INF, raw):  # only one reaper wins
                t = Task.from_json(raw)
                await self.r.zadd(self.key(t.queue), {t.to_json(): t.priority * AGING_SECONDS + time.time()})
                n += 1
        return n

    async def stats(self) -> dict[str, int]:
        names = sorted(await self.r.smembers(self.KNOWN)) or ["default"]
        sizes = await asyncio.gather(*(self.r.zcard(self.key(n)) for n in names))
        inf, dead = await asyncio.gather(self.r.zcard(self.INF), self.r.llen(self.DLQ))
        return {"queued": sum(sizes), "inflight": inf, "dead": dead, **{f"queued:{n}": z for n, z in zip(names, sizes, strict=False) if z}}

    async def dead_letters(self, limit: int = 50) -> list[Task]:
        return [Task.from_json(x) for x in await self.r.lrange(self.DLQ, 0, limit - 1)]

    async def close(self) -> None:
        await self.r.aclose()
