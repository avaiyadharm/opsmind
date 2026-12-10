"""Reproducible synthetic telemetry generator with labelled anomaly scenarios.

Synthetic data is *generated*, never produced by stressing real machines. Every row
carries ``is_anomaly`` and ``scenario`` labels so detectors can be evaluated honestly.
Source label for all rows: ``dataset_source = "synthetic:opsmind-generator-v1"``.

Normal behaviour model (per server)
* CPU: base + daily-ish sinusoid + AR(1) noise, clipped to [0, 100]
* Memory: slowly drifting base + small noise
* Disk: slowly increasing usage
* Network: log-normal bursty traffic around a base rate
* Load: proportional to CPU * cores, plus noise
* Process count: base ± small random walk
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

SOURCE = "synthetic:opsmind-generator-v1"
SCENARIOS = ("cpu_spike", "memory_leak", "disk_fill", "network_spike", "correlated", "missing_heartbeat")


@dataclass
class ServerProfile:
    name: str
    cores: int = 8
    cpu_base: float = 25.0
    mem_base: float = 45.0
    disk_base: float = 55.0
    net_base: float = 200_000.0  # bytes/s
    procs: int = 320


@dataclass
class ScenarioEvent:
    kind: str
    start: int  # step index
    duration: int  # steps


@dataclass
class GeneratorConfig:
    steps: int = 5000
    interval_seconds: int = 5
    seed: int = 42
    anomaly_rate: float = 1 / 400  # expected scenario starts per step
    start: pd.Timestamp = field(default_factory=lambda: pd.Timestamp("2026-01-01T00:00:00Z"))


class TelemetryGenerator:
    def __init__(self, config: GeneratorConfig | None = None) -> None:
        self.config = config or GeneratorConfig()
        self.rng = np.random.default_rng(self.config.seed)

    # -- normal ------------------------------------------------------------
    def normal(self, p: ServerProfile, steps: int) -> pd.DataFrame:
        rng, cfg = self.rng, self.config
        t = np.arange(steps)
        period = 17280  # one day at 5s
        ar = np.zeros(steps)
        eps = rng.normal(0, 2.5, steps)
        for i in range(1, steps):
            ar[i] = 0.85 * ar[i - 1] + eps[i]
        cpu = p.cpu_base + 10 * np.sin(2 * np.pi * t / period) + ar
        mem = p.mem_base + np.cumsum(rng.normal(0, 0.02, steps)) + rng.normal(0, 0.6, steps)
        disk = p.disk_base + t * 0.0004 + rng.normal(0, 0.05, steps)
        net_s = p.net_base * rng.lognormal(0, 0.35, steps)
        net_r = p.net_base * 1.6 * rng.lognormal(0, 0.35, steps)
        load = np.clip(cpu, 0, 100) / 100 * p.cores * rng.uniform(0.8, 1.2, steps)
        procs = p.procs + np.round(np.cumsum(rng.integers(-1, 2, steps)) * 0.2).astype(int)
        df = pd.DataFrame({
            "timestamp": cfg.start + pd.to_timedelta(t * cfg.interval_seconds, unit="s"),
            "server": p.name, "cpu_usage": cpu, "memory_usage": mem, "disk_usage": disk,
            "network_sent_rate": net_s, "network_recv_rate": net_r, "load_avg_1": load,
            "process_count": procs, "is_anomaly": 0, "scenario": "normal",
        })
        return df

    # -- anomalies ---------------------------------------------------------
    def inject(self, df: pd.DataFrame, ev: ScenarioEvent, p: ServerProfile) -> pd.DataFrame:
        rng = self.rng
        s, e = ev.start, min(ev.start + ev.duration, len(df))
        idx = df.index[s:e]
        n = len(idx)
        if n == 0:
            return df
        ramp = np.linspace(0, 1, n)
        if ev.kind == "cpu_spike":
            df.loc[idx, "cpu_usage"] = rng.uniform(88, 100, n)
            df.loc[idx, "load_avg_1"] = p.cores * rng.uniform(1.3, 2.2, n)
        elif ev.kind == "memory_leak":
            df.loc[idx, "memory_usage"] = df.loc[idx, "memory_usage"] + ramp * (96 - p.mem_base)
            df.loc[idx, "process_count"] = df.loc[idx, "process_count"] + (ramp * 25).astype(int)
        elif ev.kind == "disk_fill":
            df.loc[idx, "disk_usage"] = np.minimum(99.5, df.loc[idx, "disk_usage"] + 10 + ramp * 30)
        elif ev.kind == "network_spike":
            df.loc[idx, "network_recv_rate"] = df.loc[idx, "network_recv_rate"] * rng.uniform(15, 40, n)
            df.loc[idx, "network_sent_rate"] = df.loc[idx, "network_sent_rate"] * rng.uniform(5, 15, n)
        elif ev.kind == "correlated":
            df.loc[idx, "cpu_usage"] = rng.uniform(80, 98, n)
            df.loc[idx, "memory_usage"] = df.loc[idx, "memory_usage"] + 20 + ramp * 15
            df.loc[idx, "network_recv_rate"] = df.loc[idx, "network_recv_rate"] * rng.uniform(8, 20, n)
            df.loc[idx, "load_avg_1"] = p.cores * rng.uniform(1.5, 2.5, n)
        elif ev.kind == "missing_heartbeat":
            df.loc[idx, "scenario"] = "missing_heartbeat"
            df.loc[idx, "_drop"] = 1  # rows removed below: telemetry never arrived
            return df
        df.loc[idx, "is_anomaly"] = 1
        df.loc[idx, "scenario"] = ev.kind
        return df

    def schedule(self, steps: int, kinds: tuple[str, ...] = SCENARIOS) -> list[ScenarioEvent]:
        events: list[ScenarioEvent] = []
        i = 300  # warm-up period with only normal data
        while i < steps - 50:
            gap = int(self.rng.exponential(1 / self.config.anomaly_rate))
            i += max(gap, 120)
            if i >= steps - 50:
                break
            kind = str(self.rng.choice(kinds))
            dur = {"cpu_spike": (12, 60), "memory_leak": (120, 240), "disk_fill": (40, 120),
                   "network_spike": (6, 36), "correlated": (24, 90), "missing_heartbeat": (12, 40)}[kind]
            d = int(self.rng.integers(*dur))
            events.append(ScenarioEvent(kind, i, d))
            i += d
        return events

    def generate(self, profiles: list[ServerProfile], steps: int | None = None,
                 events: dict[str, list[ScenarioEvent]] | None = None) -> pd.DataFrame:
        steps = steps or self.config.steps
        frames = []
        for p in profiles:
            df = self.normal(p, steps)
            df["_drop"] = 0
            for ev in (events or {}).get(p.name, self.schedule(steps)):
                df = self.inject(df, ev, p)
            df = df[df["_drop"] == 0].drop(columns="_drop")
            frames.append(df)
        out = pd.concat(frames, ignore_index=True)
        for col in ("cpu_usage", "memory_usage", "disk_usage"):
            out[col] = out[col].clip(0, 100)
        out["dataset_source"] = SOURCE
        return out


def default_profiles(n: int = 4) -> list[ServerProfile]:
    base = [ServerProfile("web-01", 8, 30, 50, 55, 400_000, 350),
            ServerProfile("db-01", 16, 40, 70, 62, 250_000, 220),
            ServerProfile("cache-01", 4, 15, 60, 30, 600_000, 140),
            ServerProfile("worker-01", 8, 45, 40, 45, 100_000, 280)]
    while len(base) < n:
        i = len(base) + 1
        base.append(ServerProfile(f"node-{i:02d}", 8, 20 + 5 * (i % 5), 40 + 3 * (i % 7), 50, 200_000, 300))
    return base[:n]


if __name__ == "__main__":
    import argparse
    from pathlib import Path

    ap = argparse.ArgumentParser()
    ap.add_argument("--steps", type=int, default=8000)
    ap.add_argument("--servers", type=int, default=4)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--out", default="data/synthetic/telemetry.csv")
    a = ap.parse_args()
    gen = TelemetryGenerator(GeneratorConfig(steps=a.steps, seed=a.seed))
    data = gen.generate(default_profiles(a.servers))
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    data.to_csv(a.out, index=False)
    print(f"wrote {len(data)} rows ({data.is_anomaly.mean():.2%} anomalous) -> {a.out}")
