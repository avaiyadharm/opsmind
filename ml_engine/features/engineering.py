"""Feature engineering shared by offline training and online inference.

Using exactly the same function in both paths eliminates train/serve skew.
All rolling windows are *trailing* (only past data) -> no temporal leakage.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

SHORT = 12  # 1 minute at 5 s
LONG = 60  # 5 minutes

# Scale-free by design: percentages, rates of change and per-server z-scores. Absolute
# magnitudes (process count, bytes/s, load) differ by orders of magnitude between hosts, and a
# model trained on one fleet mis-fires on another (measured: reports/real_telemetry_evaluation.md).
FEATURES = [
    "cpu_usage", "memory_usage", "disk_usage",
    "cpu_roll_mean", "cpu_roll_std", "mem_roll_mean", "mem_roll_std",
    "cpu_roc", "mem_roc", "disk_roc", "net_recv_roc", "net_sent_roc",
    "cpu_z", "mem_z", "disk_z", "net_recv_z", "net_sent_z", "load_z", "proc_z", "missing", "gap_ratio",
]
# Human-readable mapping used to explain which raw metric drove a detection
FEATURE_TO_METRIC = {
    "cpu_usage": "cpu", "cpu_roll_mean": "cpu", "cpu_roll_std": "cpu", "cpu_roc": "cpu", "cpu_z": "cpu", "load_z": "cpu",
    "memory_usage": "memory", "mem_roll_mean": "memory", "mem_roll_std": "memory", "mem_roc": "memory", "mem_z": "memory",
    "disk_usage": "disk", "disk_roc": "disk", "disk_z": "disk",
    "net_recv_roc": "network", "net_sent_roc": "network", "net_recv_z": "network", "net_sent_z": "network",
    "proc_z": "processes", "missing": "telemetry_gap", "gap_ratio": "telemetry_gap",
}


def _per_server(g: pd.DataFrame) -> pd.DataFrame:
    g = g.copy()
    g["net_sent_log"] = np.log1p(g["network_sent_rate"].fillna(0))
    g["net_recv_log"] = np.log1p(g["network_recv_rate"].fillna(0))
    cpu, mem = g["cpu_usage"], g["memory_usage"]
    g["cpu_roll_mean"] = cpu.rolling(SHORT, min_periods=1).mean()
    g["cpu_roll_std"] = cpu.rolling(SHORT, min_periods=2).std().fillna(0)
    g["mem_roll_mean"] = mem.rolling(SHORT, min_periods=1).mean()
    g["mem_roll_std"] = mem.rolling(SHORT, min_periods=2).std().fillna(0)
    g["cpu_roc"] = cpu.diff().fillna(0)
    g["mem_roc"] = mem.diff(SHORT).fillna(0)  # change over 1 min catches slow leaks
    g["disk_roc"] = g["disk_usage"].diff(SHORT).fillna(0)
    g["net_recv_roc"] = g["net_recv_log"].diff().fillna(0)
    g["net_sent_roc"] = g["net_sent_log"].diff().fillna(0)

    def z(s: pd.Series) -> pd.Series:
        # baseline excludes the current point (shift) -> the point can't hide itself
        m = s.shift(1).rolling(LONG, min_periods=SHORT).mean()
        sd = s.shift(1).rolling(LONG, min_periods=SHORT).std()
        return ((s - m) / sd.clip(lower=1.0)).fillna(0).clip(-20, 20)

    g["cpu_z"] = z(cpu)
    g["mem_z"] = z(mem)
    g["disk_z"] = z(g["disk_usage"])
    g["net_recv_z"] = z(g["net_recv_log"]) * 5  # log-space units are small; rescale
    g["net_sent_z"] = z(g["net_sent_log"]) * 5
    g["load_z"] = z(g["load_avg_1"])
    g["proc_z"] = z(g["process_count"])
    # Gap relative to this server's own typical sampling interval, so agents configured
    # with different intervals (or compressed simulations) are not "anomalous" by default.
    typical = g["gap_seconds"].shift(1).rolling(LONG, min_periods=3).median()
    g["gap_ratio"] = (g["gap_seconds"] / typical.clip(lower=0.5)).fillna(1.0).clip(0, 20)
    return g


def build_features(df: pd.DataFrame) -> pd.DataFrame:
    if "missing" not in df:
        df = df.assign(missing=0.0)
    if "gap_seconds" not in df:
        df = df.assign(gap_seconds=5.0)
    if df["server"].nunique() == 1:  # online path: skip groupby/apply overhead
        out = _per_server(df)
    else:
        out = df.groupby("server", group_keys=False, sort=False).apply(_per_server)
    out[FEATURES] = out[FEATURES].astype(float).fillna(0.0)
    return out


def temporal_split(df: pd.DataFrame, train: float = 0.6, val: float = 0.2) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Split *each server's* series by time (never shuffle time series)."""
    parts: list[list[pd.DataFrame]] = [[], [], []]
    for _, g in df.groupby("server", sort=False):
        n = len(g)
        a, b = int(n * train), int(n * (train + val))
        parts[0].append(g.iloc[:a])
        parts[1].append(g.iloc[a:b])
        parts[2].append(g.iloc[b:])
    tr, va, te = (pd.concat(p, ignore_index=True) for p in parts)
    return tr, va, te
