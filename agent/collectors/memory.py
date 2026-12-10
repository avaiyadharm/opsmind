"""Memory collector (virtual memory + swap)."""

from __future__ import annotations

from typing import Any

import psutil

from agent.collectors import procfs
from agent.collectors.base import Collector, register
from agent.rates import CounterRate


@register
class MemoryCollector(Collector):
    name = "memory"

    def __init__(self, config) -> None:
        super().__init__(config)
        self._rates = CounterRate()

    def collect(self) -> dict[str, Any]:
        if self.config.use_procfs and procfs.procfs_available():
            return self._from_meminfo(procfs.parse_meminfo(procfs.read("meminfo")))
        vm = psutil.virtual_memory()
        sw = psutil.swap_memory()
        return {
            "source": "psutil",
            "total": vm.total,
            "available": vm.available,
            "used": vm.total - vm.available,
            "percent": round(vm.percent, 2),
            "cached": getattr(vm, "cached", None),
            "buffers": getattr(vm, "buffers", None),
            "swap_total": sw.total,
            "swap_used": sw.used,
            "swap_percent": sw.percent,
            "swap_in_per_sec": self._rates.update("sin", sw.sin),
            "swap_out_per_sec": self._rates.update("sout", sw.sout),
        }

    def _from_meminfo(self, m: dict[str, int]) -> dict[str, Any]:
        total = m.get("MemTotal", 0)
        available = m.get("MemAvailable", m.get("MemFree", 0))
        swap_total = m.get("SwapTotal", 0)
        swap_used = swap_total - m.get("SwapFree", 0)
        return {
            "source": "procfs",
            "total": total,
            "available": available,
            "used": total - available,
            "percent": round(100.0 * (total - available) / total, 2) if total else 0.0,
            "cached": m.get("Cached"),
            "buffers": m.get("Buffers"),
            "swap_total": swap_total,
            "swap_used": swap_used,
            "swap_percent": round(100.0 * swap_used / swap_total, 2) if swap_total else 0.0,
            "dirty": m.get("Dirty"),
        }
