"""WebSocket connection manager.

* Each client gets a bounded asyncio.Queue and a dedicated sender task. Broadcasting
  never awaits a slow socket: we ``put_nowait``; if a client's queue is full it is a
  slow consumer -> we drop the oldest message (metrics are superseded anyway) and
  disconnect clients that stay saturated (``max_drops``).
* Subscriptions are scoped to the client's organisation (from its JWT) and optionally
  narrowed to specific server ids / channels, so clients only receive what they need.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import uuid
from dataclasses import dataclass, field
from typing import Any

from fastapi import WebSocket

from app.core.observability import metrics

log = logging.getLogger("opsmind.ws")


@dataclass(eq=False)
class Client:
    ws: WebSocket
    organization_id: str
    user_id: str
    channels: set[str] = field(default_factory=lambda: {"metrics", "incidents", "servers"})
    servers: set[str] = field(default_factory=set)  # empty = all servers in org
    queue: asyncio.Queue = field(default_factory=lambda: asyncio.Queue(maxsize=200))
    drops: int = 0
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:8])


class ConnectionManager:
    def __init__(self, max_drops: int = 500) -> None:
        self.clients: dict[str, Client] = {}
        self.max_drops = max_drops
        self._lock = asyncio.Lock()

    async def register(self, client: Client) -> None:
        async with self._lock:
            self.clients[client.id] = client
        metrics.set("ws_connections", len(self.clients))

    async def unregister(self, client: Client) -> None:
        async with self._lock:
            self.clients.pop(client.id, None)
        metrics.set("ws_connections", len(self.clients))

    def broadcast(self, organization_id: str, channel: str, message: dict[str, Any], server_id: str | None = None) -> int:
        """Non-blocking fan-out. Returns number of clients enqueued."""
        n = 0
        for c in list(self.clients.values()):
            if c.organization_id != organization_id or channel not in c.channels:
                continue
            if server_id and c.servers and server_id not in c.servers:
                continue
            try:
                c.queue.put_nowait(message)
            except asyncio.QueueFull:
                c.drops += 1
                metrics.inc("ws_dropped_messages")
                with contextlib.suppress(asyncio.QueueEmpty):
                    c.queue.get_nowait()  # drop oldest, keep newest
                with contextlib.suppress(asyncio.QueueFull):
                    c.queue.put_nowait(message)
                if c.drops > self.max_drops:
                    log.info("disconnecting slow ws client %s", c.id)
                    asyncio.get_running_loop().create_task(self._close(c, 1013))
            n += 1
        return n

    async def _close(self, c: Client, code: int) -> None:
        with contextlib.suppress(Exception):
            await c.ws.close(code=code)
        await self.unregister(c)

    async def sender(self, c: Client) -> None:
        while True:
            msg = await c.queue.get()
            await c.ws.send_json(msg)
