"""In-process event bus (Observer pattern).

Publishers (ingestion, incident engine) don't know who listens; subscribers
(WebSocket broadcaster, notification hooks, audit) register per event type.
A failing subscriber is isolated and logged; it never breaks the publisher.
"""

from __future__ import annotations

import asyncio
import logging
from collections import defaultdict
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

log = logging.getLogger("opsmind.events")


@dataclass
class Event:
    type: str  # metrics.ingested | server.status | incident.created | incident.updated | log.ingested | ...
    organization_id: str
    data: dict[str, Any]
    server_id: str | None = None
    ts: str = field(default_factory=lambda: datetime.now(UTC).isoformat())


Handler = Callable[[Event], Awaitable[None]]


class EventBus:
    def __init__(self) -> None:
        self._subs: dict[str, list[Handler]] = defaultdict(list)

    def clear(self) -> None:
        self._subs.clear()

    def subscribe(self, event_type: str, handler: Handler) -> None:
        self._subs[event_type].append(handler)

    async def publish(self, event: Event) -> None:
        handlers = self._subs.get(event.type, []) + self._subs.get("*", [])
        results = await asyncio.gather(*(h(event) for h in handlers), return_exceptions=True)
        for r in results:
            if isinstance(r, Exception):
                log.warning("event handler failed for %s: %s", event.type, r)


bus = EventBus()
