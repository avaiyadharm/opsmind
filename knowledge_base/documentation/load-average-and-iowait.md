# Understanding Load Average, iowait and CPU Steal

High load average does not always mean high CPU usage. On Linux the load average counts tasks in the run queue plus tasks in uninterruptible sleep (state D), which are typically blocked on disk or NFS I/O.

## Interpreting combinations
- High load + high CPU user time: CPU-bound workload; scale out or optimise code.
- High load + low CPU + high iowait: storage bottleneck; check disk latency with `iostat -x` (await, %util).
- High CPU steal on a VM: the hypervisor is not giving the VM its CPU share; move or resize the instance.
- High system time + high context switches: lock contention or excessive syscalls.

## Disk I/O saturation
`%util` near 100% for a single spinning disk indicates saturation; for SSD/NVMe arrays utilization is less meaningful and latency (await) should be used instead.
