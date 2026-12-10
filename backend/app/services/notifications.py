"""Outbound incident notifications (Observer subscriber).

Posts a JSON payload to a configured webhook (Slack/Teams/PagerDuty bridges, chat-ops bots)
when an incident is created or escalated at or above a minimum severity.

* Never blocks the publisher: delivery runs in a background task.
* Retries transient failures with exponential backoff + jitter; gives up after N attempts.
* Optional HMAC-SHA256 signature header so receivers can verify authenticity.
* Payload carries identifiers and summary only — no raw logs, no secrets.
* Events bridged in from another process (``_from_redis``) are skipped, so each incident is
  notified once, by the process that created it.
"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import logging
import random

import httpx

from app.core.observability import metrics
from app.services.events import Event, EventBus

log = logging.getLogger("opsmind.notify")
SEV_ORDER = ["info", "low", "medium", "high", "critical"]


class WebhookNotifier:
    def __init__(self, url: str, min_severity: str = "high", secret: str = "", max_attempts: int = 4,
                 timeout: float = 5.0, transport: httpx.AsyncBaseTransport | None = None, base_delay: float = 1.0) -> None:
        self.url, self.min_severity, self.secret = url, min_severity, secret
        self.max_attempts, self.timeout, self.base_delay = max_attempts, timeout, base_delay
        self._transport = transport
        self._tasks: set[asyncio.Task] = set()
        self._last_sent: dict[str, str] = {}  # incident id -> highest severity already notified

    def wants(self, ev: Event) -> bool:
        if getattr(ev, "_from_redis", False) or ev.type not in ("incident.created", "incident.updated"):
            return False
        sev = ev.data.get("severity", "info")
        if SEV_ORDER.index(sev) < SEV_ORDER.index(self.min_severity):
            return False
        prev = self._last_sent.get(ev.data.get("id", ""))
        return prev is None or SEV_ORDER.index(sev) > SEV_ORDER.index(prev)  # new incident or escalation

    async def handle(self, ev: Event) -> None:
        if not self.wants(ev):
            return
        self._last_sent[ev.data["id"]] = ev.data.get("severity", "info")
        t = asyncio.create_task(self.deliver(ev))
        self._tasks.add(t)
        t.add_done_callback(self._tasks.discard)

    def payload(self, ev: Event) -> bytes:
        d = ev.data
        body = {"event": ev.type, "organization_id": ev.organization_id, "incident_id": d.get("id"), "title": d.get("title"),
                "severity": d.get("severity"), "status": d.get("status"), "hostname": d.get("hostname"),
                "detected_at": d.get("detected_at"), "simulated": d.get("is_simulated", False), "ts": ev.ts,
                "note": "AI diagnoses are hypotheses that require human review."}
        return json.dumps(body, sort_keys=True).encode()

    async def deliver(self, ev: Event) -> bool:
        body = self.payload(ev)
        headers = {"Content-Type": "application/json", "User-Agent": "OpsMind-Webhook/1.0"}
        if self.secret:
            headers["X-OpsMind-Signature"] = "sha256=" + hmac.new(self.secret.encode(), body, hashlib.sha256).hexdigest()
        async with httpx.AsyncClient(timeout=self.timeout, transport=self._transport) as client:
            for attempt in range(1, self.max_attempts + 1):
                try:
                    r = await client.post(self.url, content=body, headers=headers)
                    if r.status_code < 300:
                        metrics.inc("notifications_sent")
                        return True
                    if 400 <= r.status_code < 500 and r.status_code != 429:
                        break  # permanent rejection: don't retry
                except httpx.HTTPError as exc:
                    log.warning("webhook attempt %d failed: %s", attempt, type(exc).__name__)
                if attempt < self.max_attempts:
                    await asyncio.sleep(random.uniform(0, self.base_delay * 2 ** attempt))
        metrics.inc("notifications_failed")
        log.error("webhook delivery failed for incident %s", ev.data.get("id"))
        return False


def wire_notifications(bus: EventBus, url: str | None, min_severity: str, secret: str) -> WebhookNotifier | None:
    if not url:
        return None
    n = WebhookNotifier(url, min_severity, secret)
    bus.subscribe("incident.created", n.handle)
    bus.subscribe("incident.updated", n.handle)
    return n
