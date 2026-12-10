import asyncio
import hashlib
import hmac
import json

import httpx
from app.services.events import Event, EventBus
from app.services.notifications import WebhookNotifier, wire_notifications

from agent.collectors.network import read_sysfs_net


def ev(sev, typ="incident.created", iid="i1"):
    return Event(typ, "org", {"id": iid, "title": "High CPU on web-01", "severity": sev, "status": "open"})


async def test_webhook_signed_filtered_and_retried():
    calls = []

    def handler(req: httpx.Request):
        calls.append(req)
        return httpx.Response(503 if len(calls) == 1 else 200)  # first attempt fails transiently

    n = WebhookNotifier("https://hooks.example.test/x", "high", secret="s3cret",
                        transport=httpx.MockTransport(handler), base_delay=0.001)
    await n.handle(ev("medium"))  # below threshold
    await n.handle(ev("high"))
    await n.handle(ev("high", "incident.updated"))  # same severity again -> no duplicate
    await asyncio.gather(*n._tasks)
    assert len(calls) == 2  # one 503 + one successful retry, single notification
    body = calls[-1].content
    sig = hmac.new(b"s3cret", body, hashlib.sha256).hexdigest()
    assert calls[-1].headers["X-OpsMind-Signature"] == f"sha256={sig}"
    assert json.loads(body)["severity"] == "high"
    await n.handle(ev("critical", "incident.updated"))  # escalation -> notified again
    await asyncio.gather(*n._tasks)
    assert len(calls) == 3


async def test_webhook_gives_up_on_4xx_and_skips_bridged_events():
    calls = []
    n = WebhookNotifier("https://hooks.example.test/x", "info", transport=httpx.MockTransport(
        lambda r: calls.append(r) or httpx.Response(400)), base_delay=0.001)
    bridged = ev("critical", iid="i2")
    bridged._from_redis = True
    await n.handle(bridged)
    assert not n._tasks
    assert await n.deliver(ev("critical", iid="i3")) is False and len(calls) == 1  # no retry on 400


def test_wiring_disabled_without_url():
    assert wire_notifications(EventBus(), None, "high", "") is None


def test_sysfs_net_parser(tmp_path):
    eth = tmp_path / "eth0"
    eth.mkdir()
    (eth / "operstate").write_text("up\n")
    (eth / "carrier").write_text("1\n")
    (eth / "speed").write_text("1000\n")
    lo = tmp_path / "lo"
    lo.mkdir()
    (lo / "operstate").write_text("unknown\n")
    (lo / "speed").write_text("-1\n")  # virtual interface; carrier unreadable
    out = read_sysfs_net(tmp_path)
    assert out["eth0"] == {"operstate": "up", "carrier": True, "speed_mbps": 1000}
    assert out["lo"] == {"operstate": "unknown", "carrier": None}
    assert read_sysfs_net(tmp_path / "missing") == {}
