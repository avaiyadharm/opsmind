"""Standalone worker process: ``python -m app.workers.main [--kinds analyze_metrics,...]``.

Requires OPSMIND_REDIS_URL so the API and workers share the queue."""

from __future__ import annotations

import argparse
import asyncio
import logging
import signal
import time
from pathlib import Path

from app.core import tracing
from app.core.config import get_settings
from app.core.container import build_container
from app.core.logging import configure_logging
from app.services.events import bus
from app.workers.queue import AI_KINDS, AI_QUEUE
from app.workers.runner import WorkerPool

log = logging.getLogger("opsmind.worker")
HEARTBEAT_FILE = Path("/tmp/opsmind-worker-heartbeat")  # noqa: S108  (container-local liveness marker)


def resolve_queues(kinds: set[str] | None, shard: int | None, shards: int, queues: str) -> list[str] | None:
    """Which named queues this worker blocks on. Explicit --queues wins; --shard selects one
    analysis shard; otherwise derive from --kinds (all analysis shards / the AI queue)."""
    if queues:
        return [q for q in queues.split(",") if q]
    out: list[str] = []
    if shard is not None:
        if not 0 <= shard < shards:
            raise SystemExit(f"--shard must be in [0, {shards}) (OPSMIND_ANALYSIS_SHARDS={shards})")
        out.append(f"analyze:{shard}")
    elif kinds is None or "analyze_metrics" in kinds:
        out += [f"analyze:{i}" for i in range(shards)]
    if kinds is None or kinds & AI_KINDS:
        out.append(AI_QUEUE)
    if kinds is None:
        out.append("default")
    return out


async def _run(kinds: set[str] | None, concurrency: int, periodic: bool, queues: list[str] | None) -> None:
    s = get_settings()
    if not s.redis_url:
        raise SystemExit("standalone workers need OPSMIND_REDIS_URL (in-process workers are used otherwise)")
    c = build_container(s)
    c.tracer_provider = tracing.configure(s.otlp_traces_endpoint, "opsmind-worker", s.trace_sample_ratio)
    if c.redis is not None:
        from app.websocket.redis_bridge import publish_to_redis

        bus.subscribe("*", publish_to_redis(c.redis))  # worker events reach API WebSocket clients via Redis pub/sub
    from app.services.notifications import wire_notifications

    # incidents are created in the ML worker, so it is the process that notifies
    c.notifier = wire_notifications(bus, s.notify_webhook_url, s.notify_min_severity, s.notify_webhook_secret)
    pool = WorkerPool(c, concurrency, kinds, queues)
    tasks = pool.start(periodic=periodic)
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, pool.stop.set)
    async def heartbeat_file() -> None:
        # Liveness for the container healthcheck: written only while consumer loops are cycling
        # (pool.last_beat is refreshed on every dequeue attempt, at least once per second).
        while not pool.stop.is_set():
            if time.time() - pool.last_beat < 30:
                HEARTBEAT_FILE.write_text(str(time.time()))
            await asyncio.sleep(10)

    tasks.append(asyncio.create_task(heartbeat_file()))
    log.info("worker started kinds=%s queues=%s concurrency=%d", kinds or "all", queues, concurrency)
    await pool.stop.wait()
    log.info("graceful shutdown: finishing in-flight tasks")
    await asyncio.wait(tasks, timeout=30)
    await c.queue.close()
    if c.tracer_provider:
        await asyncio.to_thread(c.tracer_provider.shutdown)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--kinds", default="")
    ap.add_argument("--concurrency", type=int, default=2)
    ap.add_argument("--no-periodic", action="store_true")
    ap.add_argument("--shard", type=int, default=None, help="analysis shard index (0..OPSMIND_ANALYSIS_SHARDS-1)")
    ap.add_argument("--queues", default="", help="explicit comma-separated queue names")
    a = ap.parse_args()
    configure_logging()
    kinds: set[str] | None = set(filter(None, a.kinds.split(","))) or None
    queues = resolve_queues(kinds, a.shard, get_settings().analysis_shards, a.queues)
    asyncio.run(_run(kinds, a.concurrency, not a.no_periodic, queues))


if __name__ == "__main__":
    main()
