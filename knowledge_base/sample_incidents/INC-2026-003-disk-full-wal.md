# Incident Report INC-2026-003: Disk full on db-01 due to WAL accumulation

## Summary
Disk usage on db-01 increased from 62% to 99% in 40 minutes. PostgreSQL stopped accepting writes with `No space left on device`.

## Root cause
A logical replication slot belonging to a decommissioned analytics consumer prevented WAL recycling, so `pg_wal` grew continuously.

## Resolution
After confirming the consumer was decommissioned, the replication slot was dropped and WAL was recycled. Added alerting on replication slot lag and on disk growth rate.
