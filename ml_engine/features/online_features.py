"""NumPy fast path computing the feature vector of the *latest* row only.

Semantically identical to ``build_features(clean(df))[FEATURES].iloc[-1]`` (enforced by
tests/unit/test_online_features.py on randomised inputs with NaNs, invalid values and
gaps), but ~10x cheaper because it avoids per-call pandas overhead. Used by the online
detector; training keeps the readable pandas implementation.
"""

from __future__ import annotations

import warnings
from datetime import UTC, datetime

import numpy as np

from ml_engine.features.engineering import FEATURES, LONG, SHORT
from ml_engine.preprocessing.clean import BOUNDED, RAW_COLUMNS

_IDX = {c: i for i, c in enumerate(RAW_COLUMNS)}


def timestamp_seconds(v) -> float:
    if isinstance(v, int | float):
        return float(v)
    if isinstance(v, str):
        v = datetime.fromisoformat(v.replace("Z", "+00:00"))
    if v.tzinfo is None:
        v = v.replace(tzinfo=UTC)
    return v.timestamp()


def _ffill(col: np.ndarray, limit: int = 3) -> np.ndarray:
    out = col.copy()
    last, run = np.nan, 0
    for i, v in enumerate(col):
        if np.isnan(v):
            if not np.isnan(last) and run < limit:
                out[i] = last
            run += 1
        else:
            last, run = v, 0
    return out


def _win(a: np.ndarray, start: int, end: int, min_periods: int, fn) -> float:
    w = a[max(start, 0):end]
    w = w[~np.isnan(w)]
    if len(w) < min_periods:
        return np.nan
    return float(fn(w))


def _std(w: np.ndarray) -> float:
    return float(np.std(w, ddof=1))


def latest_features(rows: list[dict], interval_seconds: int = 5) -> np.ndarray:
    # --- clean: order, dedupe on timestamp (keep first), validate, missing flag, ffill, gaps
    ts = np.array([timestamp_seconds(r["timestamp"]) for r in rows])
    order = np.argsort(ts, kind="stable")
    ts = ts[order]
    keep = np.ones(len(ts), bool)
    keep[1:] = ts[1:] != ts[:-1]
    idx = order[keep]
    ts = ts[keep]
    raw = np.array([[np.nan if rows[i].get(c) is None else float(rows[i][c]) for c in RAW_COLUMNS] for i in idx], dtype=float)
    for c, (lo, hi) in BOUNDED.items():
        col = raw[:, _IDX[c]]
        col[(col < lo) | (col > hi)] = np.nan
    for c in ("network_sent_rate", "network_recv_rate", "load_avg_1", "process_count"):
        col = raw[:, _IDX[c]]
        col[col < 0] = np.nan
    missing = float(np.isnan(raw[-1]).any())
    raw = np.column_stack([_ffill(raw[:, j]) for j in range(raw.shape[1])])
    gaps = np.concatenate([[float(interval_seconds)], np.diff(ts)])

    n = len(ts)
    last = n - 1
    cpu, mem, disk = raw[:, _IDX["cpu_usage"]], raw[:, _IDX["memory_usage"]], raw[:, _IDX["disk_usage"]]
    net_s = np.log1p(np.nan_to_num(raw[:, _IDX["network_sent_rate"]], nan=0.0))
    net_r = np.log1p(np.nan_to_num(raw[:, _IDX["network_recv_rate"]], nan=0.0))

    def diff(a: np.ndarray, k: int) -> float:
        return float(a[last] - a[last - k]) if last - k >= 0 else np.nan

    def z(a: np.ndarray) -> float:
        # baseline = previous LONG points (shift(1)), needs >= SHORT valid values
        m = _win(a, last - LONG, last, SHORT, np.mean)
        sd = _win(a, last - LONG, last, SHORT, _std)
        v = (a[last] - m) / max(sd, 1.0) if not (np.isnan(m) or np.isnan(sd)) else np.nan
        return 0.0 if np.isnan(v) else float(np.clip(v, -20, 20))

    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        typical = _win(gaps, last - LONG, last, 3, np.median)
    gap_ratio = 1.0 if np.isnan(typical) else float(np.clip(gaps[last] / max(typical, 0.5), 0, 20))

    load, procs = raw[:, _IDX["load_avg_1"]], raw[:, _IDX["process_count"]]
    feats = {
        "cpu_usage": cpu[last], "memory_usage": mem[last], "disk_usage": disk[last],
        "cpu_roll_mean": _win(cpu, last - SHORT + 1, last + 1, 1, np.mean),
        "cpu_roll_std": _win(cpu, last - SHORT + 1, last + 1, 2, _std),
        "mem_roll_mean": _win(mem, last - SHORT + 1, last + 1, 1, np.mean),
        "mem_roll_std": _win(mem, last - SHORT + 1, last + 1, 2, _std),
        "cpu_roc": diff(cpu, 1), "mem_roc": diff(mem, SHORT), "disk_roc": diff(disk, SHORT),
        "net_recv_roc": diff(net_r, 1), "net_sent_roc": diff(net_s, 1),
        "cpu_z": z(cpu), "mem_z": z(mem), "disk_z": z(disk), "net_recv_z": z(net_r) * 5, "net_sent_z": z(net_s) * 5,
        "load_z": z(load), "proc_z": z(procs), "missing": missing, "gap_ratio": gap_ratio,
    }
    return np.nan_to_num(np.array([feats[f] for f in FEATURES], dtype=float), nan=0.0)
