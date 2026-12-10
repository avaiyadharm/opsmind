"""Static-ish host information + persistent agent identifier."""

from __future__ import annotations

import platform
import socket
import time
import uuid
from pathlib import Path
from typing import Any

import psutil

from agent import __version__
from agent.collectors.base import Collector, register


def persistent_agent_id(state_dir: Path) -> str:
    """UUID persisted on first run so the server sees the same identity across restarts."""
    state_dir.mkdir(parents=True, exist_ok=True)
    f = state_dir / "agent_id"
    if f.exists():
        return f.read_text().strip()
    aid = str(uuid.uuid4())
    f.write_text(aid)
    f.chmod(0o600)
    return aid


@register
class SystemCollector(Collector):
    name = "system"

    def collect(self) -> dict[str, Any]:
        boot = psutil.boot_time()
        return {
            "hostname": socket.gethostname(),
            "os": platform.system(),
            "os_release": platform.platform(terse=True),
            "kernel": platform.release(),
            "arch": platform.machine(),
            "boot_time": boot,
            "uptime_seconds": round(time.time() - boot),
            "agent_version": __version__,
            "agent_id": persistent_agent_id(self.config.state_dir),
        }
