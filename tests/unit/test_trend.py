import numpy as np
import pandas as pd
import pytest

from ml_engine.online import OnlineAnomalyDetector
from ml_engine.trend import TrendDetector, linear_fit


def rows(values, col="memory_usage", start=0):
    t0 = pd.Timestamp("2026-01-01T00:00:00Z")
    for i, v in enumerate(values, start):
        yield {"timestamp": t0 + pd.Timedelta(seconds=5 * i), col: float(v)}


def test_linear_fit():
    slope, r2 = linear_fit(np.array([1.0, 3.0, 5.0, 7.0]))
    assert slope == pytest.approx(2.0) and r2 == pytest.approx(1.0)
    assert linear_fit(np.array([5.0, 5.0, 5.0])) == (0.0, 0.0)


def test_steady_leak_fires_noise_and_drops_do_not():
    rng = np.random.default_rng(0)
    d = TrendDetector(window=60, min_rise=3.0, warmup=0)
    noisy_flat = [50 + rng.normal(0, 1.5) for _ in range(200)]
    assert not any(d.observe("a", r) for r in rows(noisy_flat))
    falling = np.linspace(60, 40, 120) + rng.normal(0, 0.2, 120)
    assert not any(d.observe("b", r) for r in rows(falling))  # memory freed: not a leak
    leak = np.linspace(40, 55, 120) + rng.normal(0, 0.3, 120)  # +15 pts over 10 min
    fired = [s for r in rows(leak) for s in d.observe("c", r)]
    assert fired and fired[0].metric == "memory" and fired[0].r2 >= 0.8 and fired[0].rise >= 3.0
    disk = [d.observe("d", r) for r in rows(np.linspace(55, 70, 80), col="disk_usage")]
    assert any(s and s[0].metric == "disk" for s in disk)


def test_host_baseline_raises_the_bar_for_drifty_hosts():
    d = TrendDetector(window=60, min_rise=3.0, warmup=200)
    # a host whose memory routinely climbs ~4 pts over 5 min and resets (caches warming up)
    saw = np.tile(np.concatenate([np.linspace(50, 54, 60), np.full(20, 50.0)]), 3)[:200]
    for r in rows(saw):
        d.observe("drifty", r)
    assert d.floor("drifty", "memory") > 3.0
    assert d.floor("quiet", "memory") == 3.0  # per host


def test_online_detector_reports_trend_contributor():
    det = OnlineAnomalyDetector.untrained_baseline(min_consecutive=2, trend=True)
    det.trend.warmup = 0
    t0 = pd.Timestamp("2026-01-01T00:00:00Z")
    rng = np.random.default_rng(1)
    res = None
    for i in range(200):
        mem = 40 + (0.15 * (i - 100) if i > 100 else 0) + rng.normal(0, 0.1)  # slow leak from sample 100
        res = det.observe("s", {"timestamp": t0 + pd.Timedelta(seconds=5 * i), "cpu_usage": 20.0, "memory_usage": mem,
                                "disk_usage": 50.0, "network_sent_rate": 1e5, "network_recv_rate": 1e5,
                                "load_avg_1": 1.0, "process_count": 300})
        if res and res.confirmed:
            break
    assert res.confirmed and res.contributors[0]["metric"] == "memory" and res.contributors[0]["detector"] == "trend"
    assert len({c["metric"] for c in res.contributors}) == len(res.contributors)  # one entry per metric


def test_irregular_clock_records_elapsed_and_excludes_disconnect():
    det = TrendDetector(window=5, min_rise=1.0, warmup=0)
    for t in [0, 4, 9, 13, 20]:
        signals = det.observe("host", {"timestamp": t, "disk_usage": 40 + t / 10})
    assert len(signals) == 1
    signal = signals[0]
    assert (signal.slope_per_min, signal.elapsed_seconds, signal.max_interval_seconds) == (6.0, 20.0, 7.0)
    assert not det.observe("host", {"timestamp": 500, "disk_usage": 60})
    assert not det.observe("host", {"timestamp": 10, "disk_usage": 90})


def test_online_replay_keeps_debounce_and_pending_state_bounded():
    det = OnlineAnomalyDetector.untrained_baseline(min_consecutive=2)
    det.calibration_samples = 12
    for row in rows([40.0] * 80):
        det.observe("host", row)
    for i in range(1000):
        det._update_baseline("host", 99, True)
    assert len(det._pending["host"]) == det.sustained
    streak = det._streak["host"]
    for row in rows([99.0, 99.0]):
        assert det.observe("host", row) is None
    assert det._streak["host"] == streak
