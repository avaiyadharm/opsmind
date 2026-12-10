"""Exponential backoff with full jitter (AWS architecture blog variant).

delay_n = random.uniform(0, min(cap, base * 2**n))

Full jitter de-synchronises many agents that lost connectivity at the same moment,
avoiding a thundering herd when the backend comes back.
"""

from __future__ import annotations

import random


class Backoff:
    def __init__(self, base: float = 1.0, cap: float = 60.0, rng: random.Random | None = None) -> None:
        self.base, self.cap = base, cap
        self.attempt = 0
        self._rng = rng or random.Random()

    def next_delay(self) -> float:
        ceiling = min(self.cap, self.base * (2 ** self.attempt))
        self.attempt = min(self.attempt + 1, 30)  # avoid huge exponents
        return self._rng.uniform(0, ceiling)

    def reset(self) -> None:
        self.attempt = 0
