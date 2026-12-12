"""LLM provider abstraction (Adapter pattern) + circuit breaker."""

from __future__ import annotations

import abc
import threading
import time
from dataclasses import dataclass


class ProviderError(Exception):
    pass


class CircuitOpenError(ProviderError):
    pass


@dataclass
class Message:
    role: str  # system | user | assistant
    content: str


class LLMProvider(abc.ABC):
    name: str = "base"
    model: str = ""

    @abc.abstractmethod
    async def complete(self, messages: list[Message], json_mode: bool = False, max_tokens: int = 1200) -> str: ...

    async def complete_structured(self, messages: list[Message], schema: dict, max_tokens: int) -> str:
        return await self.complete(messages, json_mode=True, max_tokens=max_tokens)

    async def health(self) -> bool:
        return True

    @property
    def label(self) -> str:
        return f"{self.name}:{self.model}" if self.model else self.name


class CircuitBreaker:
    """CLOSED -> (failures >= threshold) -> OPEN -> (after reset_seconds) -> HALF_OPEN
    -> success: CLOSED / failure: OPEN. Prevents hammering a dead LLM endpoint and lets
    the system fail fast into the deterministic fallback."""

    def __init__(self, threshold: int = 3, reset_seconds: float = 30.0, clock=time.monotonic) -> None:
        self.threshold, self.reset_seconds, self._clock = threshold, reset_seconds, clock
        self.failures = 0
        self.opened_at: float | None = None
        self._lock = threading.Lock()

    @property
    def state(self) -> str:
        if self.opened_at is None:
            return "closed"
        return "half_open" if self._clock() - self.opened_at >= self.reset_seconds else "open"

    def before(self) -> None:
        if self.state == "open":
            raise CircuitOpenError("LLM circuit open")

    def success(self) -> None:
        with self._lock:
            self.failures, self.opened_at = 0, None

    def failure(self) -> None:
        with self._lock:
            self.failures += 1
            if self.failures >= self.threshold or self.state == "half_open":
                self.opened_at = self._clock()


class GuardedProvider(LLMProvider):
    """Wraps any provider with a circuit breaker."""

    def __init__(self, inner: LLMProvider, breaker: CircuitBreaker | None = None) -> None:
        self.inner = inner
        self.breaker = breaker or CircuitBreaker()
        self.name, self.model = inner.name, inner.model

    async def complete(self, messages, json_mode=False, max_tokens=1200) -> str:
        self.breaker.before()
        try:
            out = await self.inner.complete(messages, json_mode, max_tokens)
        except Exception:
            self.breaker.failure()
            raise
        self.breaker.success()
        return out

    async def complete_structured(self, messages: list[Message], schema: dict, max_tokens: int) -> str:
        self.breaker.before()
        try:
            answer = await self.inner.complete_structured(messages, schema, max_tokens)
        except Exception:
            self.breaker.failure()
            raise
        self.breaker.success()
        return answer

    async def health(self) -> bool:
        return self.breaker.state != "open" and await self.inner.health()
