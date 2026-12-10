"""CPU collector. On Linux uses /proc/stat deltas; elsewhere psutil."""

from __future__ import annotations

import os
import threading
from typing import Any

import psutil

from agent.collectors import procfs
from agent.collectors.base import Collector, register
from agent.rates import CounterRate


@register
class CpuCollector(Collector):
    name = "cpu"

    def __init__(self, config) -> None:
        super().__init__(config)
        self._lock = threading.Lock()  # guards _prev against concurrent collect() calls
        self._prev: dict[str, procfs.CpuTimes] | None = None
        self._rates = CounterRate()
        self._use_proc = config.use_procfs and procfs_available()
        # Utilisation is a delta between two readings: take the first one now so the
        # first real tick already reports CPU% (otherwise every restart loses a sample).
        if self._use_proc:
            cpus, counters = procfs.parse_proc_stat(procfs.read("stat"))
            self._prev = cpus
            self._rates.update("ctxt", counters.get("ctxt", 0))
        else:
            psutil.cpu_percent(percpu=True)  # prime psutil's internal delta state
            self._rates.update("ctxt", psutil.cpu_stats().ctx_switches)

    def collect(self) -> dict[str, Any]:
        data: dict[str, Any] = {
            "logical_cores": psutil.cpu_count(logical=True),
            "physical_cores": psutil.cpu_count(logical=False),
        }
        try:
            data["load_avg"] = list(os.getloadavg())
        except OSError:
            data["load_avg"] = None
        freq = None
        try:
            f = psutil.cpu_freq()
            freq = round(f.current, 1) if f else None
        except Exception:  # not supported on some platforms/VMs
            pass
        data["freq_mhz"] = freq

        if self._use_proc:
            data.update(self._collect_procfs())
        else:
            data.update(self._collect_psutil())
        return data

    def _collect_procfs(self) -> dict[str, Any]:
        cpus, counters = procfs.parse_proc_stat(procfs.read("stat"))
        with self._lock:
            prev, self._prev = self._prev, cpus
        out: dict[str, Any] = {"source": "procfs"}
        if prev is None:
            out.update(usage=None, per_core=[])
        else:
            total = procfs.cpu_percent_between(prev["cpu"], cpus["cpu"])
            out.update(usage=total["usage"], user=total["user"], system=total["system"],
                       idle=total["idle"], iowait=total["iowait"])
            out["per_core"] = [
                procfs.cpu_percent_between(prev[k], cpus[k])["usage"]
                for k in sorted((k for k in cpus if k != "cpu" and k in prev), key=lambda s: int(s[3:]))
            ]
        out["ctx_switches_per_sec"] = self._rates.update("ctxt", counters.get("ctxt", 0))
        out["procs_running"] = counters.get("procs_running")
        return out

    def _collect_psutil(self) -> dict[str, Any]:
        per_core = psutil.cpu_percent(percpu=True)
        times = psutil.cpu_times_percent()
        stats = psutil.cpu_stats()
        return {
            "source": "psutil",
            "usage": round(sum(per_core) / len(per_core), 2) if per_core else None,
            "per_core": per_core,
            "user": times.user,
            "system": times.system,
            "idle": times.idle,
            "iowait": getattr(times, "iowait", None),
            "ctx_switches_per_sec": self._rates.update("ctxt", stats.ctx_switches),
        }


def procfs_available() -> bool:
    return procfs.procfs_available()
