# Linux /proc Metrics Reference

## /proc/stat
The first line `cpu user nice system idle iowait irq softirq steal` contains cumulative jiffies since boot. CPU utilization over an interval is computed from the difference between two readings: `usage = 1 - (Δidle + Δiowait) / Δtotal`. The `ctxt` line counts context switches; `procs_running` is the number of runnable tasks.

## /proc/meminfo
Values are in kB. `MemTotal` is usable RAM. `MemAvailable` estimates how much memory is available for starting new applications without swapping and is the preferred input for memory utilization. `Cached` and `Buffers` are reclaimable page cache. `SwapTotal` and `SwapFree` describe swap.

## /proc/loadavg
Load average is an exponentially damped moving average of the number of tasks that are runnable or in uninterruptible sleep (usually waiting for disk I/O). A load average above the core count means tasks are queuing. Because uninterruptible I/O waits are included, high load with low CPU usage usually indicates a storage problem.

## /proc/net/dev
Per-interface cumulative counters of bytes, packets, errors and drops. Throughput is the difference between two readings divided by elapsed time. Counters may reset when an interface is recreated, so negative deltas must be discarded.

## /proc/[pid]/status and stat
Per-process state (R running, S sleeping, D uninterruptible, Z zombie), threads, and memory (VmRSS). Reading another user's process details may require privileges.
