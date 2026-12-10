"""HTTP transport to the OpsMind backend (registration, batch ingest, heartbeat)."""

from __future__ import annotations

import json
import logging
import os
from pathlib import Path
from typing import Any

import httpx

from agent.config import AgentConfig

log = logging.getLogger("opsmind.agent.transport")


class TransportError(Exception):
    """Retryable failure (network error / 5xx / 429)."""


class FatalTransportError(Exception):
    """Non-retryable failure (e.g. 401 invalid token, 422 schema mismatch)."""


class BackendClient:
    def __init__(self, config: AgentConfig, http: httpx.Client | None = None) -> None:
        self.config = config
        self._http = http or httpx.Client(base_url=config.backend_url, timeout=config.request_timeout,
                                          verify=config.verify_tls)
        self._token_file = config.state_dir / "agent_token.json"
        self.credentials: dict[str, str] | None = self._load_credentials()

    # -- credentials -------------------------------------------------------
    def _load_credentials(self) -> dict[str, str] | None:
        if self._token_file.exists():
            return json.loads(self._token_file.read_text())
        return None

    def _save_credentials(self, creds: dict[str, str]) -> None:
        self.config.state_dir.mkdir(parents=True, exist_ok=True)
        tmp = Path(str(self._token_file) + ".tmp")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)  # never world-readable
        with os.fdopen(fd, "w") as fh:
            json.dump(creds, fh)
        tmp.replace(self._token_file)
        self.credentials = creds

    @property
    def registered(self) -> bool:
        return self.credentials is not None

    def _headers(self) -> dict[str, str]:
        if not self.credentials:
            return {}
        return {"Authorization": f"Agent {self.credentials['agent_id']}:{self.credentials['token']}"}

    # -- calls -------------------------------------------------------------
    def _post(self, path: str, body: dict[str, Any], auth: bool = True) -> dict[str, Any]:
        try:
            r = self._http.post(path, json=body, headers=self._headers() if auth else {})
        except httpx.HTTPError as exc:
            raise TransportError(f"{type(exc).__name__}: {exc}") from exc
        if r.status_code in (429,) or r.status_code >= 500:
            raise TransportError(f"HTTP {r.status_code}")
        if r.status_code >= 400:
            raise FatalTransportError(f"HTTP {r.status_code}: {r.text[:300]}")
        return r.json()

    def register(self, system_info: dict[str, Any]) -> None:
        if not self.config.enrollment_key:
            raise FatalTransportError("agent is not registered and OPSMIND_AGENT_ENROLLMENT_KEY is not set")
        resp = self._post("/api/v1/agents/register", {
            "enrollment_key": self.config.enrollment_key,
            "hostname": system_info["hostname"], "operating_system": system_info["os"],
            "kernel_version": system_info["kernel"], "architecture": system_info["arch"],
            "agent_version": system_info["agent_version"], "machine_id": system_info["agent_id"],
        }, auth=False)
        self._save_credentials({"agent_id": resp["agent_id"], "token": resp["token"], "server_id": resp["server_id"]})
        log.info("registered agent %s for server %s", resp["agent_id"], resp["server_id"])

    def send_batch(self, events: list[dict[str, Any]]) -> dict[str, Any]:
        return self._post("/api/v1/metrics/batch", {"events": events})

    def heartbeat(self, info: dict[str, Any]) -> dict[str, Any]:
        return self._post("/api/v1/agents/heartbeat", info)

    def close(self) -> None:
        self._http.close()
