# Incident Report INC-2026-001: CPU runaway on web-01

## Summary
CPU utilization on web-01 rose from a 30% baseline to 98% for 22 minutes. Response latency p95 increased from 180 ms to 2.4 s.

## Timeline
- 10:02 Deployment of release 4.12 to web tier.
- 10:05 CPU anomaly detected on web-01; load average 14 on 8 cores.
- 10:09 Top process `node` at 780% CPU; logs show repeated `regex timeout` warnings.
- 10:24 Release rolled back; CPU returned to baseline.

## Root cause
A regular expression introduced in release 4.12 exhibited catastrophic backtracking on certain user-agent strings.

## Resolution
Rolled back release; fixed the regular expression; added a CPU regression test.

## Lessons
Correlate CPU anomalies with deployment events first.
