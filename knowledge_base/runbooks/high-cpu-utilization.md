# Runbook: High CPU Utilization

## Symptoms
- Host CPU usage stays above 85% for several minutes.
- Load average (1m) exceeds the number of logical cores.
- Request latency increases; health checks may time out.

## Possible causes
- A runaway process or busy loop in an application (look for one process near 100% of a core).
- Increased legitimate traffic (CPU rises together with network receive rate).
- Garbage-collection storms in JVM/.NET/Go services when memory is under pressure.
- Cron or batch jobs scheduled at the same time (check the start time of top processes).
- CPU steal on virtual machines when the hypervisor is oversubscribed (steal time > 5%).

## Investigation steps
1. Identify the top processes by CPU: `top -o %CPU` or `ps -eo pid,ppid,comm,%cpu,%mem --sort=-%cpu | head`.
2. Check whether usage is user or system time. High system time suggests syscalls, context switching or I/O.
3. Compare with network throughput: correlated growth points to load rather than a defect.
4. Check the process start time; a recently restarted process may be warming caches.
5. Check iowait: high iowait means the CPU is idle waiting for disk, not computing.
6. Review application logs for retry loops or repeated error signatures around the start of the spike.

## Remediation (requires operator approval)
- Scale out the service or add capacity if the load is legitimate.
- Throttle or reschedule batch jobs.
- Roll back a recent deployment if a code change introduced the regression.
- Never kill unknown processes on production hosts without confirming ownership.
