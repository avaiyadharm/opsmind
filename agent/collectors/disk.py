"""Disk capacity + I/O throughput collector."""

from __future__ import annotations

from typing import Any

import psutil

from agent.collectors.base import Collector, register
from agent.rates import CounterRate

_SKIP_FS = {"tmpfs", "devtmpfs", "squashfs", "overlay", "autofs", "devfs", "nullfs"}


@register
class DiskCollector(Collector):
    name = "disk"

    def __init__(self, config) -> None:
        super().__init__(config)
        self._rates = CounterRate()

    def collect(self) -> dict[str, Any]:
        partitions = []
        for p in psutil.disk_partitions(all=False):
            if p.fstype in _SKIP_FS or p.mountpoint.startswith(("/System/Volumes/VM", "/private/var/vm")):
                continue
            try:
                u = psutil.disk_usage(p.mountpoint)
            except (PermissionError, OSError):
                continue
            partitions.append({"mount": p.mountpoint, "fstype": p.fstype, "total": u.total,
                               "used": u.used, "free": u.free, "percent": u.percent})
        root = psutil.disk_usage("/")
        io = psutil.disk_io_counters()
        out: dict[str, Any] = {
            "percent": root.percent, "total": root.total, "used": root.used, "free": root.free,
            "partitions": partitions[:20],
        }
        if io is not None:
            out.update(
                read_bytes_per_sec=self._rates.update("rb", io.read_bytes),
                write_bytes_per_sec=self._rates.update("wb", io.write_bytes),
                read_ops_per_sec=self._rates.update("rc", io.read_count),
                write_ops_per_sec=self._rates.update("wc", io.write_count),
            )
        return out
