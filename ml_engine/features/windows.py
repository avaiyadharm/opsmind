"""Bounded time-series windows.

``RingBuffer``      fixed-capacity circular buffer (O(1) append, O(1) memory per slot).
``RollingStats``    O(1) rolling mean/std over the last ``n`` values using running sums
                    (numerically fine for bounded percentages; Welford would be preferred
                    for unbounded-magnitude data).
``TimeSeriesWindow`` sorted (timestamp, value) pairs with binary-search range queries.
"""

from __future__ import annotations

import bisect
import math
from collections.abc import Iterator
from typing import Generic, TypeVar

T = TypeVar("T")


class RingBuffer(Generic[T]):
    def __init__(self, capacity: int) -> None:
        if capacity <= 0:
            raise ValueError("capacity must be positive")
        self.capacity = capacity
        self._buf: list[T | None] = [None] * capacity
        self._start = 0
        self._size = 0

    def append(self, item: T) -> T | None:
        """Append; returns the evicted element when full, else None."""
        evicted = None
        if self._size < self.capacity:
            self._buf[(self._start + self._size) % self.capacity] = item
            self._size += 1
        else:
            evicted = self._buf[self._start]
            self._buf[self._start] = item
            self._start = (self._start + 1) % self.capacity
        return evicted

    def __len__(self) -> int:
        return self._size

    def __iter__(self) -> Iterator[T]:
        for i in range(self._size):
            yield self._buf[(self._start + i) % self.capacity]  # type: ignore[misc]

    def __getitem__(self, idx: int) -> T:
        if idx < 0:
            idx += self._size
        if not 0 <= idx < self._size:
            raise IndexError(idx)
        return self._buf[(self._start + idx) % self.capacity]  # type: ignore[return-value]

    def last(self) -> T | None:
        return self[-1] if self._size else None

    def to_list(self) -> list[T]:
        return list(self)


class RollingStats:
    def __init__(self, window: int) -> None:
        self.buf: RingBuffer[float] = RingBuffer(window)
        self._sum = 0.0
        self._sumsq = 0.0

    def push(self, x: float) -> None:
        old = self.buf.append(x)
        self._sum += x
        self._sumsq += x * x
        if old is not None:
            self._sum -= old
            self._sumsq -= old * old

    @property
    def n(self) -> int:
        return len(self.buf)

    @property
    def mean(self) -> float:
        return self._sum / self.n if self.n else 0.0

    @property
    def std(self) -> float:
        if self.n < 2:
            return 0.0
        var = (self._sumsq - self._sum * self._sum / self.n) / (self.n - 1)
        return math.sqrt(max(var, 0.0))

    def zscore(self, x: float) -> float:
        s = self.std
        return 0.0 if s < 1e-9 else (x - self.mean) / s


class TimeSeriesWindow:
    """Keeps points sorted by timestamp; range queries via ``bisect`` in O(log n + k).
    Out-of-order inserts (late agent batches) are placed correctly with insort."""

    def __init__(self, max_points: int = 10_000) -> None:
        self.ts: list[float] = []
        self.values: list[float] = []
        self.max_points = max_points

    def add(self, t: float, v: float) -> None:
        i = bisect.bisect_right(self.ts, t)
        self.ts.insert(i, t)
        self.values.insert(i, v)
        if len(self.ts) > self.max_points:
            del self.ts[0], self.values[0]

    def range(self, t0: float, t1: float) -> list[tuple[float, float]]:
        lo = bisect.bisect_left(self.ts, t0)
        hi = bisect.bisect_right(self.ts, t1)
        return list(zip(self.ts[lo:hi], self.values[lo:hi], strict=False))
