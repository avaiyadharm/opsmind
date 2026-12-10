# Incident Report INC-2026-002: Memory leak in worker-01

## Summary
Memory utilization on worker-01 grew linearly from 40% to 96% over 3 hours until the OOM killer terminated the `celery` worker process.

## Evidence
- Memory growth rate of roughly 18% per hour with no corresponding increase in jobs processed.
- Kernel log: `Out of memory: Killed process 4121 (celery)`.
- Process count increased by 25 as orphaned child processes accumulated.

## Root cause
Child processes were not reaped after a task timeout, each holding a 200 MB buffer.

## Resolution
Restarted the worker as mitigation; fixed task timeout handling to terminate and reap children; set `max_tasks_per_child`.
