"""Network throughput/errors + optional authorized HTTP health-check latency."""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any

import httpx
import psutil

from agent.collectors.base import Collector, register
from agent.rates import CounterRate


@register
class NetworkCollector(Collector):
    name = "network"

    def __init__(self, config) -> None:
        super().__init__(config)
        self._rates = CounterRate()

    def collect(self) -> dict[str, Any]:
        io = psutil.net_io_counters()
        stats = psutil.net_if_stats()
        out: dict[str, Any] = {
            "bytes_sent": io.bytes_sent,
            "bytes_recv": io.bytes_recv,
            "sent_per_sec": self._rates.update("bs", io.bytes_sent),
            "recv_per_sec": self._rates.update("br", io.bytes_recv),
            "packets_sent_per_sec": self._rates.update("ps", io.packets_sent),
            "packets_recv_per_sec": self._rates.update("pr", io.packets_recv),
            "errin": io.errin, "errout": io.errout, "dropin": io.dropin, "dropout": io.dropout,
            "interfaces": {name: {"up": s.isup, "speed_mbps": s.speed, "mtu": s.mtu}
                           for name, s in list(stats.items())[:16]},
        }
        sysfs = read_sysfs_net()
        for name, info in sysfs.items():
            out["interfaces"].setdefault(name, {}).update(info)
        if self.config.health_checks:
            out["health_checks"] = [self._check(url) for url in self.config.health_checks]
        return out

    def _check(self, url: str) -> dict[str, Any]:
        start = time.perf_counter()
        try:
            r = httpx.get(url, timeout=3.0, verify=self.config.verify_tls)
            return {"url": url, "status": r.status_code, "latency_ms": round((time.perf_counter() - start) * 1000, 2)}
        except httpx.HTTPError as exc:
            return {"url": url, "status": None, "error": type(exc).__name__}


SYS_NET = Path("/sys/class/net")


def read_sysfs_net(root: Path = SYS_NET, limit: int = 16) -> dict[str, dict[str, Any]]:
    """Linux /sys/class/net/<iface>/{operstate,carrier,speed,mtu}: the kernel's view of
    link state. ``operstate`` (RFC 2863: up/down/dormant/unknown) is more precise than
    psutil's boolean; ``carrier`` says whether a physical link is detected. Reading a
    virtual interface's ``speed`` raises EINVAL, so every file is read defensively.
    Returns {} on non-Linux systems."""
    if not root.is_dir():
        return {}

    def rd(p: Path) -> str | None:
        try:
            return p.read_text().strip()
        except OSError:
            return None

    out: dict[str, dict[str, Any]] = {}
    for iface in sorted(root.iterdir())[:limit]:
        info: dict[str, Any] = {"operstate": rd(iface / "operstate")}
        carrier = rd(iface / "carrier")
        info["carrier"] = None if carrier is None else carrier == "1"
        speed = rd(iface / "speed")
        if speed and speed.lstrip("-").isdigit() and int(speed) > 0:
            info["speed_mbps"] = int(speed)
        out[iface.name] = info
    return out
