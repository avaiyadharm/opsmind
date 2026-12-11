"""Time-based regression for sustained increases in memory or disk utilization.

Each fit uses at most one bounded window per metric and host. The absolute rise
and R² gates are calibrated on the original nominal window. Sleep and disconnection
break continuity. Reported slopes use the actual observation times.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field

import numpy as np

from ml_engine.checkpoint import TrendState, ring
from ml_engine.features.online_features import timestamp_seconds
from ml_engine.features.windows import RingBuffer

TREND_METRICS = {"memory_usage": "memory", "disk_usage": "disk"}


@dataclass
class TrendSignal:
    metric: str
    rise: float
    slope_per_min: float
    r2: float
    elapsed_seconds: float
    max_interval_seconds: float
    observations: int


@dataclass
class _HostState:
    values: dict[str, deque[tuple[float, float]]] = field(default_factory=dict)
    rises: dict[str, RingBuffer[float]] = field(default_factory=dict)
    seen: int = 0
    latest: float = float("-inf")


def linear_fit(y: np.ndarray, x: np.ndarray | None = None) -> tuple[float, float]:
    """OLS slope in units of x, and fraction of variance explained."""
    if x is None:
        x = np.arange(len(y), dtype=float)
    xc, yc = x - x.mean(), y - y.mean()
    sxx, syy = float(xc @ xc), float(yc @ yc)
    if not sxx or not syy:
        return 0.0, 0.0
    sxy = float(xc @ yc)
    return sxy / sxx, min(1.0, sxy * sxy / (sxx * syy))


class TrendDetector:
    def __init__(self, window: int = 36, min_rise: float = 3.0, min_r2: float = 0.8, warmup: int = 360,
                 host_quantile: float = 0.995, interval_seconds: float = 5.0, max_gap_seconds: float | None = None) -> None:
        if window < 2 or interval_seconds <= 0 or (max_gap_seconds is not None and max_gap_seconds <= 0):
            raise ValueError("A trend requires at least two observations and positive time intervals")
        self.window, self.min_rise, self.min_r2 = window, min_rise, min_r2
        self.warmup, self.host_quantile, self.interval = warmup, host_quantile, interval_seconds
        self.max_gap = max_gap_seconds if max_gap_seconds is not None else 4 * interval_seconds
        self._hosts: dict[str, _HostState] = {}

    def snapshot(self, server_id: str) -> TrendState | None:
        h = self._hosts.get(server_id)
        if h is None:
            return None
        return TrendState(values={k: list(v) for k, v in h.values.items()},
                          rises={k: v.to_list() for k, v in h.rises.items()}, seen=h.seen, latest=h.latest)

    def restore(self, server_id: str, saved: TrendState) -> bool:
        for key, points in saved.values.items():
            if (key not in TREND_METRICS or len(points) > self.window
                    or any(t > saved.latest or not 0 <= value <= 100 for t, value in points)
                    or any(b[0] <= a[0] for a, b in zip(points, points[1:], strict=False))):
                return False
        if any(k not in TREND_METRICS.values() or len(v) > self.warmup for k, v in saved.rises.items()):
            return False
        self._hosts[server_id] = _HostState({k: deque(v, maxlen=self.window) for k, v in saved.values.items()},
                                            {k: ring(v, max(1, self.warmup)) for k, v in saved.rises.items()},
                                            saved.seen, saved.latest)
        return True

    def reset_host(self, server_id: str) -> None:
        self._hosts.pop(server_id, None)

    def floor(self, server_id: str, metric: str) -> float:
        h = self._hosts.get(server_id)
        if h is None or h.seen < self.warmup or metric not in h.rises or len(h.rises[metric]) < 10:
            return self.min_rise
        return max(self.min_rise, float(np.quantile(h.rises[metric].to_list(), self.host_quantile)))

    def observe(self, server_id: str, row: dict) -> list[TrendSignal]:
        t = timestamp_seconds(row["timestamp"])
        h = self._hosts.setdefault(server_id, _HostState())
        if not np.isfinite(t) or t <= h.latest:
            return []
        h.latest = t
        h.seen += 1
        horizon = self.interval * (self.window - 1)
        signals = []
        for col, metric in TREND_METRICS.items():
            value = row.get(col)
            if value is None or not 0 <= value <= 100:
                continue
            if col not in h.values:
                h.values[col] = deque(maxlen=self.window)
            points = h.values[col]
            if points and t - points[-1][0] > self.max_gap:
                points.clear()
            points.append((t, value))
            # Keep one observation at or just before the left edge for irregular streams.
            while len(points) > 2 and points[1][0] <= t - horizon:
                points.popleft()
            elapsed = t - points[0][0]
            if len(points) < self.window and elapsed < horizon:
                continue
            times, values = np.asarray(points).T
            slope, r2 = linear_fit(values, times - times[0])
            rise = slope * elapsed
            # Up to one extra interval may bracket the nominal window. Compare
            # against the floor using only the supported nominal duration.
            tested_rise = slope * min(elapsed, horizon)
            threshold = self.floor(server_id, metric)
            if h.seen <= self.warmup:
                if metric not in h.rises:
                    h.rises[metric] = RingBuffer(self.warmup)
                h.rises[metric].append(max(tested_rise, 0.0))
            if tested_rise >= threshold and r2 >= self.min_r2:
                signals.append(TrendSignal(metric, round(rise, 2), round(slope * 60, 3), round(r2, 3),
                                           round(elapsed, 3), round(float(np.diff(times).max()), 3), len(points)))
        return signals
