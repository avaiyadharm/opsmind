# Runbook: Memory Leak and OOM Killer

## Symptoms
- Memory utilization grows steadily over minutes or hours without returning to baseline.
- Swap usage increases; the system becomes sluggish (swap thrashing).
- Kernel log shows `Out of memory: Killed process` or containers report `OOMKilled`.

## Background
Linux reports `MemAvailable` in /proc/meminfo as an estimate of memory that can be allocated without swapping. When available memory is exhausted, the OOM killer selects a victim process using its `oom_score` (proportional to memory usage, adjusted by `oom_score_adj`).

## Investigation steps
1. Confirm the trend: is used memory growing linearly (leak) or did it step up (new workload)?
2. Find processes with growing RSS: `ps -eo pid,comm,rss --sort=-rss | head` sampled over time.
3. Check `dmesg -T | grep -i oom` or `journalctl -k | grep -i "killed process"`.
4. For containers, compare usage against the cgroup memory limit (`memory.max` in cgroup v2).
5. Check whether the page cache is large: cached memory is reclaimable and is not a leak.
6. Correlate with deployments; leaks often appear after a release.

## Remediation (requires operator approval)
- Restart the leaking service as a temporary mitigation and capture a heap profile first if possible.
- Set memory limits so a single service cannot exhaust the host.
- File a defect with heap dumps / profiles attached.
