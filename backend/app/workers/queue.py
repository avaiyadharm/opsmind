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
from app.workers import redis_scripts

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
                       score=priority*AGING + enqueue_ts  (atomic Lua claim across queues)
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
        key = self.key(task.queue)
        inserted = await self.r.eval(redis_scripts.ENQUEUE, 3, key, self.KNOWN, key + ":retry",
                                     self.maxsize, task.queue, task.priority * AGING_SECONDS + time.time(), task.to_json())
        if not inserted:
            raise QueueFull(f"redis queue {task.queue} full")

    async def dequeue(self, timeout: float = 1.0, queues: list[str] | None = None) -> Task | None:
        deadline = time.monotonic() + timeout
        token = uuid.uuid4().hex
        while True:
            names = queues or sorted(await self.r.smembers(self.KNOWN)) or ["default"]
            keys = [self.INF]
            for name in names:
                keys.extend([self.key(name), self.key(name) + ":retry"])
            now = time.time()
            raw = await self.r.eval(redis_scripts.CLAIM, len(keys), *keys, now, now + self.vt, token, AGING_SECONDS)
            if raw is not None:
                task = Task.from_json(raw)
                task._raw = f"{token}|{raw}"  # type: ignore[attr-defined]
                return task
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return None
            await asyncio.sleep(min(0.05, remaining))

    async def ack(self, task: Task) -> None:
        await self.r.zrem(self.INF, getattr(task, "_raw", task.to_json()))

    async def renew(self, task: Task) -> bool:
        raw = getattr(task, "_raw", task.to_json())
        return bool(await self.r.zadd(self.INF, {raw: time.time() + self.vt}, xx=True, ch=True))

    async def retry_later(self, task: Task, delay: float) -> None:
        await self.r.eval(redis_scripts.RETRY, 2, self.INF, self.key(task.queue) + ":retry",
                          getattr(task, "_raw", task.to_json()), time.time() + max(0, delay), task.to_json())

    async def dead_letter(self, task: Task) -> None:
        await self.r.eval(redis_scripts.DEAD_LETTER, 2, self.INF, self.DLQ,
                          getattr(task, "_raw", task.to_json()), task.to_json())

    async def requeue_expired(self) -> int:
        now = time.time()
        expired = await self.r.zrangebyscore(self.INF, 0, now, start=0, num=128)
        recovered = 0
        for member in expired:
            # V1 inflight members are plain JSON. Accept them during a drained upgrade.
            raw = member if member.startswith("{") else member.partition("|")[2]
            task = Task.from_json(raw)
            recovered += await self.r.eval(redis_scripts.RECOVER, 2, self.INF, self.key(task.queue), member,
                                           now, task.priority * AGING_SECONDS + now, raw)
        return recovered

    async def stats(self) -> dict[str, int]:
        names = sorted(await self.r.smembers(self.KNOWN)) or ["default"]
        sizes = await asyncio.gather(*(self.r.zcard(self.key(n)) for n in names))
        delayed = await asyncio.gather(*(self.r.zcard(self.key(n) + ":retry") for n in names))
        inf, dead = await asyncio.gather(self.r.zcard(self.INF), self.r.llen(self.DLQ))
        return {"queued": sum(sizes), "delayed": sum(delayed), "inflight": inf, "dead": dead,
                **{f"queued:{n}": z for n, z in zip(names, sizes, strict=True) if z}}

    async def dead_letters(self, limit: int = 50) -> list[Task]:
        return [Task.from_json(x) for x in await self.r.lrange(self.DLQ, 0, limit - 1)]

    async def close(self) -> None:
        await self.r.aclose()
