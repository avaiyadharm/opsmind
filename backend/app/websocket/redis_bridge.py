"""Cross-process event delivery: workers publish bus events to Redis pub/sub; each API
replica subscribes and forwards to its local WebSocket clients."""

from __future__ import annotations

import asyncio
import json
import logging
from dataclasses import asdict

from app.services.events import Event

log = logging.getLogger("opsmind.ws.redis")
CHANNEL = "opsmind:events"


def publish_to_redis(redis):
    async def handler(ev: Event) -> None:
        if getattr(ev, "_from_redis", False):
            return
        await redis.publish(CHANNEL, json.dumps(asdict(ev), default=str))

    return handler


async def subscribe_from_redis(redis, deliver) -> None:
    while True:
        try:
            pubsub = redis.pubsub()
            await pubsub.subscribe(CHANNEL)
            async for msg in pubsub.listen():
                if msg.get("type") != "message":
                    continue
                ev = Event(**json.loads(msg["data"]))
                ev._from_redis = True  # type: ignore[attr-defined]
                await deliver(ev)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            log.warning("redis subscription lost (%s); reconnecting", exc)
            await asyncio.sleep(2)
