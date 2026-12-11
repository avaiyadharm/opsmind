# V4 performance and capacity

## Measurement scope

The paired intake command runs V3 and V4 with a disposable PostgreSQL 16.6 container limited to one CPU and 400 MiB. It makes three simultaneous bursts of one event for each of 100 enrolled clients. Redis and workers are disabled. Both runs accepted 300 requests with zero HTTP errors. Unrelated verification ran on the same machine while these measurements were taken. The values capture the observed load on that host. Treat the difference as inconclusive pending repeated quiet runs.

The in-memory process selection benchmark measures ranking only. The remaining collector phases include enumerating processes, requesting metadata and normalizing output. The roughly twofold ranking speedup cannot establish the same whole-agent speedup.

## Service-level indicators

| Indicator | Measurement boundary |
| --- | --- |
| Intake success | Accepted HTTP responses divided by requests over the same burst and payload mix |
| Intake p95 | Client request latency including network and API queue time |
| Analysis freshness | Time from durable intake to persisted analysis completion |
| AI job freshness | Age of the oldest accepted, incomplete job per organization |
| Delivery restoration time | Time from broker recovery until pending work commits |
| Retrieval usefulness | Judged relevant evidence and response quality on independently labelled examples |

Production throughput must remain below the sustainable rate of the slowest stage. The worker-disabled ingestion run cannot establish that operating rate. Track pending job age and backlog during stepped load, replay and failover tests. Model provider time and database lock occupancy are expected to affect AI worker capacity and need separate measurement.
