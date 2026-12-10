"""Choose the trend-detector window by measurement.

    python -m ml_engine.evaluation.trend_sweep [--windows 24 36 60] [--seeds 5]

For each window size: memory-leak detection delay (simulated scenarios through the online
detector), trend false alarms on healthy synthetic telemetry, and trend alarms on the real
telemetry recorded from the development machine. Writes reports/trend_sweep.json.
"""

from __future__ import annotations

import argparse
import json
import random
import statistics
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "scripts")]

from simulate import VirtualAgent  # noqa: E402

from ai_engine.evaluation.evaluate_diagnosis import run_scenario  # noqa: E402
from ml_engine.evaluation.real_telemetry import COLS, replay  # noqa: E402
from ml_engine.online import OnlineAnomalyDetector  # noqa: E402
from ml_engine.synthetic import GeneratorConfig, TelemetryGenerator, default_profiles  # noqa: E402
from ml_engine.trend import TrendDetector  # noqa: E402

RAW = ("cpu_usage", "memory_usage", "disk_usage", "network_sent_rate", "network_recv_rate", "load_avg_1", "process_count")


def detector(window: int, model_dir: Path) -> OnlineAnomalyDetector:
    d = OnlineAnomalyDetector.from_registry(model_dir, "isolation_forest")
    d.trend = TrendDetector(window=window, warmup=360)
    return d


def is_trend(r) -> bool:
    return bool(r and r.confirmed and any(c.get("detector") == "trend" for c in r.contributors))


def sweep(windows: list[int], seeds: int, real_csv: Path, model_dir: Path) -> list[dict]:
    real = pd.read_csv(real_csv, header=None, names=COLS) if real_csv.exists() else None
    if real is not None:
        real["timestamp"] = pd.to_datetime(real["timestamp"], utc=True)
    out = []
    for window in windows:
        delays: list[int | None] = []
        for seed in range(seeds):
            _, onset, res, at = run_scenario(detector(window, model_dir), "memory_leak", 1000 + seed, "worker-01", 72)
            delays.append((at - onset) * 5 if res is not None and at is not None else None)
        false_alarms, samples = 0, 0
        for seed in range(2):
            for host in ("web-01", "db-01", "cache-01", "worker-01"):
                d = detector(window, model_dir)
                profile = next(p for p in default_profiles(4) if p.name == host)
                df = TelemetryGenerator(GeneratorConfig(seed=4000 + seed)).normal(profile, 2500)
                agent = VirtualAgent(profile, {k: df[k].to_numpy() for k in RAW}, rng=random.Random(seed))
                t0, in_episode = datetime(2026, 1, 1, tzinfo=timezone.utc), False
                for i in range(2500):
                    ev = agent.next_event(t0 + timedelta(seconds=5 * i))
                    alarm = is_trend(d.observe(host, {"timestamp": t0 + timedelta(seconds=5 * i), **{k: ev[k] for k in RAW}}))
                    false_alarms += alarm and not in_episode
                    in_episode = alarm
                    samples += 1
        real_trend = []
        if real is not None:
            real_trend = [a for a in replay(real, detector(window, model_dir))
                          if any(c.get("detector") == "trend" for c in a["contributors"])]
        found = [x for x in delays if x is not None]
        row = {"window_samples": window, "window_minutes": window * 5 / 60, "leak_delays_s": delays,
               "leak_detected": f"{len(found)}/{len(delays)}", "leak_mean_delay_s": round(statistics.mean(found), 1) if found else None,
               "leak_max_delay_s": max(found) if found else None,
               "synthetic_trend_false_alarms": false_alarms, "synthetic_server_hours": round(samples * 5 / 3600, 1),
               "real_trend_alarms": len(real_trend), "real_trend_alarm_times": [a["t"] for a in real_trend]}
        print(json.dumps({k: v for k, v in row.items() if k != "real_trend_alarm_times"}))
        out.append(row)
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--windows", type=int, nargs="+", default=[24, 36, 60])
    ap.add_argument("--seeds", type=int, default=5)
    ap.add_argument("--real", default=str(ROOT / "data/raw/real_macbook_metrics.csv"))
    ap.add_argument("--model-dir", default=str(ROOT / "artifacts/models"))
    a = ap.parse_args()
    res = sweep(a.windows, a.seeds, Path(a.real), Path(a.model_dir))
    Path(ROOT / "reports").mkdir(exist_ok=True)
    Path(ROOT / "reports/trend_sweep.json").write_text(json.dumps(res, indent=2))


if __name__ == "__main__":
    main()
