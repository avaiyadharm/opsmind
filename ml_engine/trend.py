"""Trend detection for slow-growing resources (memory leaks, filling disks).

Point-anomaly models (Isolation Forest, autoencoders) score one sample at a time; during a
slow leak every individual sample looks normal, so they react late. This detector looks at
the *shape* of the recent series instead:

1. Fit an ordinary-least-squares line to the last ``window`` values (O(window) per sample).
   Default 36 samples (3 min), chosen by ``ml_engine.evaluation.trend_sweep``: fastest window
   with no trend alarms on synthetic healthy data or on the real development-machine data.
2. ``rise`` = slope × (window − 1): how much the metric climbed across the window.
3. Fire when the climb is
   * steady:          coefficient of determination R² ≥ ``min_r2`` (a ramp, not noise), and
   * large:           rise ≥ ``min_rise`` percentage points (absolute floor), and
   * unusual here:    rise ≥ the 99.5th percentile of this host's own rises seen during
                      warm-up (per-host baselining, same idea as the anomaly threshold).

Only upward trends fire: memory or disk *falling* is not a leak. Leaks slower than
``min_rise`` per window are not caught here; threshold alert rules cover those.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from ml_engine.features.windows import RingBuffer

TREND_METRICS = {"memory_usage": "memory", "disk_usage": "disk"}


@dataclass
class TrendSignal:
    metric: str
    rise: float  # percentage points across the window
    slope_per_min: float
    r2: float


@dataclass
class _HostState:
    values: dict[str, RingBuffer[float]] = field(default_factory=dict)
    rises: dict[str, RingBuffer[float]] = field(default_factory=dict)
    seen: int = 0


def linear_fit(y: np.ndarray) -> tuple[float, float]:
    """Return (slope per sample, R²) of an OLS fit y = a + b·x, x = 0..n-1."""
    n = len(y)
    x = np.arange(n, dtype=float)
    xm, ym = x.mean(), y.mean()
    sxx = float(((x - xm) ** 2).sum())
    sxy = float(((x - xm) * (y - ym)).sum())
    syy = float(((y - ym) ** 2).sum())
    if sxx == 0:
        return 0.0, 0.0
    slope = sxy / sxx
    r2 = (sxy * sxy) / (sxx * syy) if syy > 0 else 0.0
    return slope, r2


class TrendDetector:
    def __init__(self, window: int = 36, min_rise: float = 3.0, min_r2: float = 0.8, warmup: int = 360,
                 host_quantile: float = 0.995, interval_seconds: float = 5.0) -> None:
        self.window, self.min_rise, self.min_r2 = window, min_rise, min_r2
        self.warmup, self.host_quantile, self.interval = warmup, host_quantile, interval_seconds
        self._hosts: dict[str, _HostState] = {}

    def floor(self, server_id: str, metric: str) -> float:
        """Rise needed to fire for this host: max(absolute floor, host's own 99.5th percentile)."""
        h = self._hosts.get(server_id)
        if h is None or h.seen < self.warmup or metric not in h.rises or len(h.rises[metric]) < 10:
            return self.min_rise
        return max(self.min_rise, float(np.quantile(h.rises[metric].to_list(), self.host_quantile)))

    def observe(self, server_id: str, row: dict) -> list[TrendSignal]:
        h = self._hosts.setdefault(server_id, _HostState())
        h.seen += 1
        signals: list[TrendSignal] = []
        for col, metric in TREND_METRICS.items():
            v = row.get(col)
            if v is None or not np.isfinite(v):
                continue
            buf = h.values.setdefault(col, RingBuffer(self.window))
            buf.append(float(v))
            if len(buf) < self.window:
                continue
            slope, r2 = linear_fit(np.array(buf.to_list()))
            rise = slope * (self.window - 1)
            floor = self.floor(server_id, metric)
            if h.seen <= self.warmup:  # learn what "normal drift" looks like on this host
                h.rises.setdefault(metric, RingBuffer(self.warmup)).append(max(rise, 0.0))
            if rise >= floor and r2 >= self.min_r2:
                signals.append(TrendSignal(metric, round(rise, 2), round(slope * 60 / self.interval, 3), round(r2, 3)))
        return signals
