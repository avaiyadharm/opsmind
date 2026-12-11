"""Process collector: top-N by CPU and memory.

Privacy: we deliberately never read ``cmdline`` or ``environ`` — they routinely
contain secrets. Only name/pid/ppid/status/resource usage are collected.
Processes that exit mid-iteration (NoSuchProcess) or that we may not inspect
(AccessDenied, common without root) are skipped.
"""

from __future__ import annotations

import heapq
import time
from typing import Any

import psutil

from agent.collectors.base import Collector, register

_ATTRS = ["pid", "ppid", "name", "status", "cpu_percent", "memory_percent", "num_threads", "create_time"]


@register
class ProcessCollector(Collector):
    name = "process"

    def __init__(self, config) -> None:
        super().__init__(config)
        # psutil's cpu_percent needs a previous sample per process; prime it.
        for p in psutil.process_iter(["pid"]):
            try:
                p.cpu_percent(None)
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                pass

    def collect(self) -> dict[str, Any]:
        now = time.time()
        procs: list[dict[str, Any]] = []
        status_counts: dict[str, int] = {}
        total = 0
        for p in psutil.process_iter(_ATTRS):
            total += 1
            info = p.info
            status = info.get("status") or "unknown"
            status_counts[status] = status_counts.get(status, 0) + 1
            if info.get("cpu_percent") is None and info.get("memory_percent") is None:
                continue  # AccessDenied produced only None values
            ct = info.get("create_time")
            procs.append({
                "pid": info["pid"], "ppid": info.get("ppid"), "name": (info.get("name") or "?")[:128],
                "status": info.get("status"), "cpu_percent": round(info.get("cpu_percent") or 0.0, 2),
                "memory_percent": round(info.get("memory_percent") or 0.0, 3),
                "num_threads": info.get("num_threads"),
                "create_time": ct, "running_seconds": round(now - ct, 1) if ct else None,
            })
        n = self.config.top_processes
        by_cpu = heapq.nlargest(n, procs, key=lambda p: p["cpu_percent"])
        by_mem = heapq.nlargest(n, procs, key=lambda p: p["memory_percent"])
        top = {p["pid"]: p for p in by_cpu + by_mem}
        return {"count": total, "status_counts": status_counts, "top": list(top.values())}
