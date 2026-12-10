"""OpsMind self-observability: in-process counters + histograms, exported in
Prometheus text format at ``/metrics``. Kept dependency-free and lock-protected.

Avoiding recursive monitoring loops: these metrics are *never* fed back into the
anomaly pipeline as telemetry; they are only exposed for scraping.
"""

from __future__ import annotations

import bisect
import threading
from collections import defaultdict

_BUCKETS = [0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0, 30.0]


class Registry:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.counters: dict[tuple[str, tuple], float] = defaultdict(float)
        self.gauges: dict[tuple[str, tuple], float] = {}
        self.hists: dict[tuple[str, tuple], list[float]] = {}  # bucket counts + [sum, count]

    def inc(self, name: str, value: float = 1.0, **labels: str) -> None:
        with self._lock:
            self.counters[(name, tuple(sorted(labels.items())))] += value

    def set(self, name: str, value: float, **labels: str) -> None:
        with self._lock:
            self.gauges[(name, tuple(sorted(labels.items())))] = value

    def observe(self, name: str, seconds: float, **labels: str) -> None:
        key = (name, tuple(sorted(labels.items())))
        with self._lock:
            h = self.hists.setdefault(key, [0.0] * (len(_BUCKETS) + 2))
            idx = bisect.bisect_left(_BUCKETS, seconds)  # binary search for the bucket
            for i in range(idx, len(_BUCKETS)):
                h[i] += 1
            h[-2] += seconds
            h[-1] += 1

    def quantile(self, name: str, q: float, **labels: str) -> float | None:
        """Approximate quantile from bucket counts (upper bound of the bucket)."""
        h = self.hists.get((name, tuple(sorted(labels.items()))))
        if not h or not h[-1]:
            return None
        target = q * h[-1]
        for i, b in enumerate(_BUCKETS):
            if h[i] >= target:
                return b
        return float("inf")

    def snapshot(self) -> dict:
        with self._lock:
            return {
                "counters": {f"{n}{dict(lbl)}": v for (n, lbl), v in self.counters.items()},
                "gauges": {f"{n}{dict(lbl)}": v for (n, lbl), v in self.gauges.items()},
                "histograms": {f"{n}{dict(lbl)}": {"count": h[-1], "sum": round(h[-2], 4)} for (n, lbl), h in self.hists.items()},
            }

    def render_prometheus(self) -> str:
        def fmt(labels: tuple, extra: dict | None = None) -> str:
            items = list(labels) + list((extra or {}).items())
            return "{" + ",".join(f'{k}="{v}"' for k, v in items) + "}" if items else ""

        lines: list[str] = []
        with self._lock:
            for (n, lbl), v in sorted(self.counters.items()):
                lines.append(f"opsmind_{n}_total{fmt(lbl)} {v}")
            for (n, lbl), v in sorted(self.gauges.items()):
                lines.append(f"opsmind_{n}{fmt(lbl)} {v}")
            for (n, lbl), h in sorted(self.hists.items()):
                for i, b in enumerate(_BUCKETS):
                    lines.append(f"opsmind_{n}_bucket{fmt(lbl, {'le': b})} {h[i]}")
                lines.append(f"opsmind_{n}_bucket{fmt(lbl, {'le': '+Inf'})} {h[-1]}")
                lines.append(f"opsmind_{n}_sum{fmt(lbl)} {h[-2]}")
                lines.append(f"opsmind_{n}_count{fmt(lbl)} {h[-1]}")
        return "\n".join(lines) + "\n"


metrics = Registry()
