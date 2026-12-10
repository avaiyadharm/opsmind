"""Two API processes sharing Redis: an event ingested through one must reach a WebSocket
client connected to the other (regression: with 2 uvicorn workers clients saw ~50 %)."""

import asyncio
import os

import pytest
from app.services.events import Event, EventBus
from app.websocket.redis_bridge import publish_to_redis, subscribe_from_redis

URL = os.environ.get("OPSMIND_TEST_REDIS_URL")
pytestmark = pytest.mark.skipif(not URL, reason="OPSMIND_TEST_REDIS_URL not set")


async def test_events_cross_processes_exactly_once():
    import redis.asyncio as aioredis

    r_a, r_b = aioredis.from_url(URL, decode_responses=True), aioredis.from_url(URL, decode_responses=True)
    got_a, got_b = [], []

    async def deliver_a(ev):
        got_a.append(ev)

    async def deliver_b(ev):
        got_b.append(ev)

    subs = [asyncio.create_task(subscribe_from_redis(r_a, deliver_a)), asyncio.create_task(subscribe_from_redis(r_b, deliver_b))]
    await asyncio.sleep(0.3)
    bus_a = EventBus()  # process A's bus, wired as in create_app when Redis is configured
    bus_a.subscribe("*", publish_to_redis(r_a))
    for i in range(5):
        await bus_a.publish(Event("metrics.ingested", "org", {"n": i}, "srv"))
    await asyncio.sleep(0.5)
    for t in subs:
        t.cancel()
    await asyncio.gather(*subs, return_exceptions=True)
    assert [e.data["n"] for e in got_a] == list(range(5))  # originating process: once each
    assert [e.data["n"] for e in got_b] == list(range(5))  # other process: once each
    await r_a.aclose()
    await r_b.aclose()
