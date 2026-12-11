import random
import time

import pytest

from agent.buffering.sqlite_buffer import SQLiteBuffer
from agent.collectors import CollectorFactory, procfs
from agent.collectors.logs import redact
from agent.config import AgentConfig
from agent.monitor import Monitor, build_event
from agent.rates import CounterRate
from agent.transport.backoff import Backoff
from agent.transport.client import TransportError

PROC_STAT_1 = "cpu  100 0 50 800 50 0 0 0 0 0\ncpu0 50 0 25 400 25 0 0 0\ncpu1 50 0 25 400 25 0 0 0\nctxt 1000\nprocs_running 3\n"
PROC_STAT_2 = "cpu  160 0 70 860 60 0 0 0 0 0\ncpu0 100 0 40 420 30 0 0 0\ncpu1 60 0 30 440 30 0 0 0\nctxt 1600\nprocs_running 5\n"


def test_proc_stat_cpu_percent():
    a, _ = procfs.parse_proc_stat(PROC_STAT_1)
    b, counters = procfs.parse_proc_stat(PROC_STAT_2)
    pct = procfs.cpu_percent_between(a["cpu"], b["cpu"])
    # Δtotal=150, Δidle+iowait=70 -> usage=80/150
    assert pct["usage"] == pytest.approx(53.33, abs=0.01)
    assert counters["ctxt"] == 1600 and counters["procs_running"] == 5
    assert procfs.cpu_percent_between(a["cpu0"], b["cpu0"])["usage"] == pytest.approx(72.22, abs=0.01)  # 65/90


def test_meminfo_and_loadavg():
    m = procfs.parse_meminfo("MemTotal:  1000 kB\nMemAvailable: 250 kB\nHugePages_Total: 0\n")
    assert m["MemTotal"] == 1000 * 1024 and m["HugePages_Total"] == 0
    assert procfs.parse_loadavg("0.50 0.40 0.30 1/200 999") == (0.5, 0.4, 0.3)


def test_counter_rate_handles_first_sample_and_reset():
    r = CounterRate()
    assert r.update("x", 100, now=0.0) is None
    assert r.update("x", 300, now=2.0) == 100.0
    assert r.update("x", 50, now=4.0) is None  # counter reset -> no bogus negative rate
    assert r.update("x", 150, now=5.0) == 100.0
    assert r.update("x", 160, now=5.0) is None  # zero elapsed


def test_backoff_full_jitter_bounds():
    b = Backoff(base=1, cap=8, rng=random.Random(1))
    delays = [b.next_delay() for _ in range(8)]
    assert all(0 <= d <= c for d, c in zip(delays, [1, 2, 4, 8, 8, 8, 8, 8]))
    b.reset()
    assert b.attempt == 0


def test_sqlite_buffer_idempotent_bounded(tmp_path):
    buf = SQLiteBuffer(tmp_path / "b.db", max_rows=3)
    for i in range(5):
        buf.put({"event_id": f"e{i}", "v": i})
    buf.put({"event_id": "e4", "v": 99})  # duplicate ignored
    assert len(buf) == 3 and buf.dropped == 2
    batch = buf.peek(10)
    assert [e["event_id"] for e in batch] == ["e2", "e3", "e4"] and batch[-1]["v"] == 4
    buf.ack(["e2", "e3"])
    assert [e["event_id"] for e in buf.peek(10)] == ["e4"]


def test_redaction():
    s = redact("Authorization: Bearer abc.def.ghi password=hunter2 api_key: XYZ AKIAABCDEFGHIJKLMNOP")
    assert "hunter2" not in s and "XYZ" not in s and "abc.def" not in s and "AKIA" not in s


def test_real_collectors_produce_valid_event(tmp_path):
    cfg = AgentConfig(state_dir=tmp_path, top_processes=5)
    cols = CollectorFactory.create_all(cfg)
    assert set(CollectorFactory.names()) >= {"cpu", "memory", "disk", "network", "process", "system", "logs"}
    time.sleep(0.3)
    snap = {c.name: c.safe_collect() for c in cols}
    ev = build_event(snap)
    assert 0 <= ev["memory_usage"] <= 100 and 0 <= ev["disk_usage"] <= 100
    assert ev["process_count"] > 0 and len(ev["processes"]) <= 10
    assert all("cmdline" not in p and "environ" not in p for p in ev["processes"])  # privacy
    assert snap["system"]["agent_id"] == cols[[c.name for c in cols].index("system")].collect()["agent_id"]  # persistent


def test_log_collector_tails_only_new_complete_lines(tmp_path):
    f = tmp_path / "app.log"
    f.write_text("old line\n")
    c = CollectorFactory.create("logs", AgentConfig(state_dir=tmp_path, log_files=(str(f),)))
    with f.open("a") as fh:
        fh.write("ERROR token=secret123 failed\npartial")
    lines = c.collect()["lines"]
    assert [x["line"] for x in lines] == ["ERROR token=[REDACTED] failed"]
    f.write_text("rotated\n")  # truncation -> restart from 0
    assert [x["line"] for x in c.collect()["lines"]] == ["rotated"]


class FakeClient:
    def __init__(self, fail_times=0):
        self.fail_times, self.batches, self.registered = fail_times, [], True

    def register(self, info):
        pass

    def send_batch(self, events):
        if self.fail_times:
            self.fail_times -= 1
            raise TransportError("down")
        self.batches.append(events)
        return {"accepted": len(events)}

    def heartbeat(self, info):
        return {}

    def close(self):
        pass


def test_monitor_buffers_offline_then_flushes(tmp_path):
    client = FakeClient(fail_times=1)
    m = Monitor(AgentConfig(state_dir=tmp_path, batch_size=2), client=client)
    for _ in range(3):
        m.queue.put(m.collect_once())
    with pytest.raises(TransportError):
        m.flush()
    assert len(m.buffer) == 3  # nothing lost while backend is down
    assert m.flush() == 3 and len(m.buffer) == 0
    assert [len(b) for b in client.batches] == [2, 1]


def test_procfs_cpu_collector_reports_on_first_tick(tmp_path, monkeypatch):
    """Regression: the /proc/stat reader must be primed so the first tick has CPU%."""
    from agent.collectors import cpu as cpu_mod

    reads = iter([PROC_STAT_1, PROC_STAT_2])
    monkeypatch.setattr(cpu_mod.procfs, "read", lambda name: next(reads))
    monkeypatch.setattr(cpu_mod, "procfs_available", lambda: True)
    c = cpu_mod.CpuCollector(AgentConfig(state_dir=tmp_path, use_procfs=True))
    out = c.collect()
    assert out["source"] == "procfs" and out["usage"] == pytest.approx(53.33, abs=0.01)
    assert len(out["per_core"]) == 2 and out["ctx_switches_per_sec"] is not None


def test_agent_buffer_rolls_back_insert_if_pruning_fails(tmp_path):
    import sqlite3

    from agent.buffering.sqlite_buffer import SQLiteBuffer

    path = tmp_path / "outbox.db"
    buffer = SQLiteBuffer(path, max_rows=1)
    try:
        buffer.put({"event_id": "first"})
        with sqlite3.connect(path) as conn:
            conn.execute("CREATE TRIGGER simulate_failure BEFORE DELETE ON outbox "
                         "BEGIN SELECT RAISE(ABORT, 'simulated prune failure'); END")
        with pytest.raises(sqlite3.IntegrityError, match="simulated prune failure"):
            buffer.put({"event_id": "second"})
        assert buffer.peek(10) == [{"event_id": "first"}]
        assert buffer.dropped == 0
    finally:
        buffer.close()
