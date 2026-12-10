"""Collector abstraction + factory (Strategy/Factory patterns).

Each collector is a small object with one responsibility (SRP). The monitor only
depends on the abstract ``Collector`` interface, so new collectors are added by
registering a subclass — the monitor never changes (Open/Closed principle).
"""

from __future__ import annotations

import abc
import logging
from collections.abc import Callable
from typing import Any, ClassVar

from agent.config import AgentConfig

log = logging.getLogger("opsmind.agent")


class Collector(abc.ABC):
    name: ClassVar[str]

    def __init__(self, config: AgentConfig) -> None:
        self.config = config

    @abc.abstractmethod
    def collect(self) -> dict[str, Any]:
        """Return a JSON-serialisable snapshot. Must not raise for expected OS errors."""

    def safe_collect(self) -> dict[str, Any]:
        try:
            return self.collect()
        except Exception as exc:  # isolate one failing collector from the others
            log.warning("collector %s failed: %s", self.name, exc)
            return {"_error": str(exc)}


class CollectorFactory:
    _registry: ClassVar[dict[str, type[Collector]]] = {}

    @classmethod
    def register(cls, klass: type[Collector]) -> type[Collector]:
        cls._registry[klass.name] = klass
        return klass

    @classmethod
    def create(cls, name: str, config: AgentConfig) -> Collector:
        try:
            return cls._registry[name](config)
        except KeyError as exc:
            raise ValueError(f"unknown collector {name!r}; known={sorted(cls._registry)}") from exc

    @classmethod
    def create_all(cls, config: AgentConfig, names: list[str] | None = None) -> list[Collector]:
        return [cls.create(n, config) for n in (names or sorted(cls._registry))]

    @classmethod
    def names(cls) -> list[str]:
        return sorted(cls._registry)


register: Callable[[type[Collector]], type[Collector]] = CollectorFactory.register
