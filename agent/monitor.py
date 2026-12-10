"""Agent runtime: producer/consumer pipeline.

    ┌──────────────┐  bounded queue.Queue   ┌──────────────┐   SQLite outbox   ┌──────────┐
    │ collector    │ ─────────────────────▶ │ sender       │ ───────────────▶  │ backend  │
    │ thread (tick)│   (spill to disk when  │ thread       │   peek/ack batch  │ /batch   │
    │  ↳ pool of   │    the queue is full)  │ (backoff on  │                   └──────────┘
    │    collectors│                        │  failures)   │
    └──────────────┘                        └──────────────┘
           heartbeat thread ──────────────────────────────────────────────▶ /heartbeat

Concurrency notes
* Collectors are I/O-bound (syscalls, /proc reads) -> a small ThreadPoolExecutor runs
  them in parallel each tick; the GIL is released during syscalls.
* ``queue.Queue`` is internally a mutex + two condition variables, so producer/consumer
  hand-off is race-free without extra locking.
* The SQLite outbox has its own mutex (see buffering.sqlite_buffer).
* ``threading.Event`` is the single shutdown signal; every wait uses ``stop.wait(t)``
  so SIGTERM wakes threads immediately instead of sleeping out the interval.
"""

from __future__ import annotations

import logging
import queue
import signal
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from typing import Any

from agent.buffering.sqlite_buffer import SQLiteBuffer
from agent.collectors import CollectorFactory
from agent.config import AgentConfig
from agent.transport.backoff import Backoff
from agent.transport.client import BackendClient, FatalTransportError, TransportError

log = logging.getLogger("opsmind.agent")


def build_event(snap: dict[str, Any]) -> dict[str, Any]:
    """Flatten collector output into the backend's MetricEvent schema."""
    cpu, mem, disk, net, proc = (snap.get(k, {}) for k in ("cpu", "memory", "disk", "network", "process"))
    load = cpu.get("load_avg") or [None, None, None]
    return {
        "event_id": str(uuid.uuid4()),
        "timestamp": datetime.now(UTC).isoformat(),
        "cpu_usage": cpu.get("usage"),
        "memory_usage": mem.get("percent"),
        "disk_usage": disk.get("percent"),
        "network_sent_rate": net.get("sent_per_sec"),
        "network_recv_rate": net.get("recv_per_sec"),
        "load_avg_1": load[0],
        "process_count": proc.get("count"),
        "details": {
            "cpu": {k: cpu.get(k) for k in ("per_core", "user", "system", "idle", "iowait", "freq_mhz",
                                             "logical_cores", "physical_cores", "ctx_switches_per_sec", "source")},
            "load_avg": load,
            "memory": {k: mem.get(k) for k in ("total", "used", "available", "cached", "buffers",
                                                "swap_percent", "swap_used", "swap_total")},
            "disk": {k: disk.get(k) for k in ("read_bytes_per_sec", "write_bytes_per_sec", "read_ops_per_sec",
                                               "write_ops_per_sec", "total", "used", "partitions")},
            "network": {k: net.get(k) for k in ("errin", "errout", "dropin", "dropout", "packets_sent_per_sec",
                                                 "packets_recv_per_sec", "interfaces", "health_checks")},
            "process_status": proc.get("status_counts"),
        },
        "processes": proc.get("top", []),
        "logs": [{"source": entry["source"], "message": entry["line"]} for entry in snap.get("logs", {}).get("lines", [])],
    }


class Monitor:
    def __init__(self, config: AgentConfig, client: BackendClient | None = None) -> None:
        self.config = config
        config.state_dir.mkdir(parents=True, exist_ok=True)
        self.collectors = CollectorFactory.create_all(config)
        self._system = next(c for c in self.collectors if c.name == "system")
        self.queue: queue.Queue[dict[str, Any]] = queue.Queue(maxsize=config.queue_maxsize)
        self.buffer = SQLiteBuffer(config.state_dir / "buffer.db", max_rows=config.buffer_max_rows)
        self.client = client or BackendClient(config)
        self.stop = threading.Event()
        self._pool = ThreadPoolExecutor(max_workers=4, thread_name_prefix="collector")
        self.stats = {"ticks": 0, "sent": 0, "send_failures": 0, "spilled": 0}
        self._stats_lock = threading.Lock()

    def _inc(self, key: str, n: int = 1) -> None:
        with self._stats_lock:
            self.stats[key] += n

    # ---- producer -------------------------------------------------------
    def collect_once(self) -> dict[str, Any]:
        futures = {c.name: self._pool.submit(c.safe_collect) for c in self.collectors if c.name != "system"}
        snap = {name: f.result(timeout=self.config.collection_interval * 2) for name, f in futures.items()}
        return build_event(snap)

    def _collector_loop(self) -> None:
        next_tick = time.monotonic()
        while not self.stop.is_set():
            try:
                event = self.collect_once()
                try:
                    self.queue.put_nowait(event)
                except queue.Full:  # backpressure: spill directly to durable buffer
                    self.buffer.put(event)
                    self._inc("spilled")
                self._inc("ticks")
            except Exception:
                log.exception("collection tick failed")
            # fixed-rate schedule that does not drift with collection time
            next_tick += self.config.collection_interval
            self.stop.wait(max(0.0, next_tick - time.monotonic()))

    # ---- consumer -------------------------------------------------------
    def _drain_queue(self) -> None:
        while True:
            try:
                self.buffer.put(self.queue.get_nowait())
            except queue.Empty:
                return

    def _ensure_registered(self) -> None:
        if not self.client.registered:
            self.client.register(self._system.collect())

    def flush(self) -> int:
        """Send everything buffered; returns number of events acknowledged. Raises TransportError."""
        self._drain_queue()
        self._ensure_registered()
        sent = 0
        while batch := self.buffer.peek(self.config.batch_size):
            resp = self.client.send_batch(batch)
            # The server returns accepted + duplicate ids; both are safe to delete locally.
            self.buffer.ack([e["event_id"] for e in batch])
            sent += resp.get("accepted", 0)
            self._inc("sent", len(batch))
        return sent

    def _sender_loop(self) -> None:
        backoff = Backoff(base=1.0, cap=60.0)
        while not self.stop.is_set():
            try:
                item = self.queue.get(timeout=1.0)
                self.buffer.put(item)
                self.flush()
                backoff.reset()
            except queue.Empty:
                continue
            except TransportError as exc:
                self._inc("send_failures")
                delay = backoff.next_delay()
                log.warning("send failed (%s); %d buffered; retry in %.1fs", exc, len(self.buffer), delay)
                self.stop.wait(delay)
            except FatalTransportError as exc:
                log.error("fatal transport error: %s — agent stopping", exc)
                self.stop.set()

    def _heartbeat_loop(self) -> None:
        while not self.stop.wait(self.config.heartbeat_interval):
            if not self.client.registered:
                continue
            try:
                self.client.heartbeat({"buffered": len(self.buffer), "dropped": self.buffer.dropped,
                                       "stats": dict(self.stats), **self._system.collect()})
            except (TransportError, FatalTransportError) as exc:
                log.debug("heartbeat failed: %s", exc)

    # ---- lifecycle ------------------------------------------------------
    def run(self) -> None:
        for sig in (signal.SIGINT, signal.SIGTERM):
            signal.signal(sig, lambda *_: self.stop.set())
        threads = [threading.Thread(target=t, name=n, daemon=True) for t, n in (
            (self._collector_loop, "collector"), (self._sender_loop, "sender"), (self._heartbeat_loop, "heartbeat"))]
        for t in threads:
            t.start()
        log.info("agent running: interval=%.1fs backend=%s", self.config.collection_interval, self.config.backend_url)
        while not self.stop.is_set():
            self.stop.wait(1.0)
        log.info("shutting down…")
        for t in threads:
            t.join(timeout=self.config.request_timeout + 2)
        try:
            self.flush()
        except Exception as exc:  # leave data in the durable buffer for next start
            log.info("final flush incomplete (%s); %d events kept on disk", exc, len(self.buffer))
        self._pool.shutdown(wait=False)
        self.buffer.close()
        self.client.close()
