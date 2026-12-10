"""Rate computation from monotonically increasing kernel counters.

Kernel counters (bytes sent, sectors read, ...) only ever increase until they wrap
or the interface/device is reset. ``rate = (v2 - v1) / (t2 - t1)``. If ``v2 < v1`` a
reset/wrap happened; we cannot know the true delta, so we report ``None`` for that
interval instead of a huge negative or bogus number. First observation -> ``None``.
"""

from __future__ import annotations

import threading
import time


class CounterRate:
    """Thread-safe per-key rate calculator. O(1) time per update, O(k) space."""

    def __init__(self, clock=time.monotonic) -> None:
        self._last: dict[str, tuple[float, float]] = {}
        self._lock = threading.Lock()
        self._clock = clock

    def update(self, key: str, value: float, now: float | None = None) -> float | None:
        now = self._clock() if now is None else now
        with self._lock:
            prev = self._last.get(key)
            self._last[key] = (now, value)
        if prev is None:
            return None
        t0, v0 = prev
        dt = now - t0
        if dt <= 0 or value < v0:  # clock anomaly or counter reset/wrap
            return None
        return (value - v0) / dt
