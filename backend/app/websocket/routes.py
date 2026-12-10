"""WebSocket endpoints. Auth: the first message must be ``{"type":"auth","token":"<access JWT>"}``
within 5 s (keeps tokens out of URLs/access logs). Clients may then send
``{"type":"subscribe","channels":[...],"servers":[...]}``. Server sends periodic pings."""

from __future__ import annotations

import asyncio
import contextlib
import logging

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from app.api.dependencies import user_from_token
from app.core.errors import Unauthorized
from app.websocket.manager import Client

router = APIRouter()
log = logging.getLogger("opsmind.ws")
CHANNELS = {"metrics", "incidents", "servers", "logs", "anomalies"}


async def _serve(ws: WebSocket, default_channels: set[str]) -> None:
    await ws.accept()
    try:
        msg = await asyncio.wait_for(ws.receive_json(), timeout=5)
        if msg.get("type") != "auth":
            raise Unauthorized("auth required")
        user = user_from_token(str(msg.get("token", "")))
    except (TimeoutError, Unauthorized, ValueError, KeyError, WebSocketDisconnect):
        with contextlib.suppress(Exception):
            await ws.close(code=4401)
        return
    manager = ws.app.state.container.ws
    client = Client(ws, user.organization_id, user.id, channels=set(default_channels))
    await manager.register(client)
    await ws.send_json({"type": "ready", "channels": sorted(client.channels)})
    sender = asyncio.create_task(manager.sender(client))

    async def pinger():
        while True:
            await asyncio.sleep(20)
            client.queue.put_nowait({"type": "ping"}) if not client.queue.full() else None

    ping = asyncio.create_task(pinger())
    try:
        while True:
            data = await ws.receive_json()
            if data.get("type") == "subscribe":
                chans = set(data.get("channels") or client.channels) & CHANNELS
                client.channels = chans or client.channels
                client.servers = {str(s) for s in (data.get("servers") or [])[:100]}
                await ws.send_json({"type": "subscribed", "channels": sorted(client.channels), "servers": sorted(client.servers)})
    except (WebSocketDisconnect, RuntimeError):
        pass
    except Exception as exc:
        log.info("ws client %s error: %s", client.id, exc)
    finally:
        sender.cancel()
        ping.cancel()
        await manager.unregister(client)


@router.websocket("/ws/metrics")
async def ws_metrics(ws: WebSocket):
    await _serve(ws, {"metrics", "servers", "anomalies"})


@router.websocket("/ws/incidents")
async def ws_incidents(ws: WebSocket):
    await _serve(ws, {"incidents", "servers"})


@router.websocket("/ws/live")
async def ws_live(ws: WebSocket):
    await _serve(ws, {"metrics", "incidents", "servers", "anomalies", "logs"})
