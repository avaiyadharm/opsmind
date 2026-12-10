"""Direct Linux /proc parsers (educational + used in production on Linux).

These read the same kernel interfaces psutil uses, demonstrating how the numbers
are actually produced:

* ``/proc/stat``    first line ``cpu  user nice system idle iowait irq softirq steal ...``
  values are cumulative *jiffies* (USER_HZ ticks, usually 1/100 s) since boot.
  CPU% over an interval = 1 - (Δidle+Δiowait)/Δtotal.
  ``ctxt`` = total context switches since boot; ``procs_running`` = runnable tasks.
* ``/proc/meminfo`` ``Key:   value kB`` lines. MemAvailable is the kernel's estimate
  of memory available for new workloads without swapping (better than MemFree).
* ``/proc/loadavg`` 1/5/15-minute exponentially-damped run-queue averages.

Every parser accepts the file *text* so it can be unit-tested on macOS too.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

PROC = Path("/proc")


def procfs_available() -> bool:
    return (PROC / "stat").exists()


@dataclass(frozen=True)
class CpuTimes:
    user: int
    nice: int
    system: int
    idle: int
    iowait: int
    irq: int
    softirq: int
    steal: int

    @property
    def idle_all(self) -> int:
        return self.idle + self.iowait

    @property
    def total(self) -> int:
        return self.user + self.nice + self.system + self.idle + self.iowait + self.irq + self.softirq + self.steal


def parse_proc_stat(text: str) -> tuple[dict[str, CpuTimes], dict[str, int]]:
    cpus: dict[str, CpuTimes] = {}
    counters: dict[str, int] = {}
    for line in text.splitlines():
        parts = line.split()
        if not parts:
            continue
        if parts[0].startswith("cpu"):
            nums = [int(x) for x in parts[1:9]] + [0] * (8 - len(parts[1:9]))
            cpus[parts[0]] = CpuTimes(*nums)
        elif parts[0] in ("ctxt", "processes", "procs_running", "procs_blocked", "btime", "intr"):
            counters[parts[0]] = int(parts[1])
    return cpus, counters


def cpu_percent_between(a: CpuTimes, b: CpuTimes) -> dict[str, float]:
    dt = b.total - a.total
    if dt <= 0:
        return {"usage": 0.0, "user": 0.0, "system": 0.0, "idle": 100.0, "iowait": 0.0}

    def pct(x: float) -> float:
        return round(100.0 * x / dt, 2)

    return {
        "usage": pct(dt - (b.idle_all - a.idle_all)),
        "user": pct((b.user + b.nice) - (a.user + a.nice)),
        "system": pct(b.system - a.system),
        "idle": pct(b.idle - a.idle),
        "iowait": pct(b.iowait - a.iowait),
    }


def parse_meminfo(text: str) -> dict[str, int]:
    """Return values in bytes."""
    out: dict[str, int] = {}
    for line in text.splitlines():
        if ":" not in line:
            continue
        key, rest = line.split(":", 1)
        fields = rest.split()
        if not fields:
            continue
        val = int(fields[0])
        if len(fields) > 1 and fields[1].lower() == "kb":
            val *= 1024
        out[key.strip()] = val
    return out


def parse_loadavg(text: str) -> tuple[float, float, float]:
    a, b, c = text.split()[:3]
    return float(a), float(b), float(c)


def read(name: str) -> str:
    return (PROC / name).read_text()
