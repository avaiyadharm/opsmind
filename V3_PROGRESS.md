# OpsMind V3 progress

| Task | Priority | Status | Evidence and limits |
| --- | --- | --- | --- |
| Audit and baseline | High | Implemented | Source audit, GitHub run lookup and paired NAB baseline. System throughput and live-model baselines remain pending. |
| Browser CI | High | Implemented | Ubuntu 24.04 pin and retained failure artifacts. Hosted run requires push authorization. |
| Public CPU feature experiment | High | Verified | Same splits, fingerprint, seed and calibration quantile. Earlier detection on some events with additional false positives on two series. Independent validation remains pending. |
| Diagnosis and indexing durability | High | Pending | Analysis outbox exists. Diagnosis and indexing publish after database commit. |
| Independent RAG and live diagnosis | High | Pending | V2 authored corpus and historical live scores remain reference measurements. |
| Production benchmarks and Kubernetes | Medium | Pending | Production-like PostgreSQL, worker and WebSocket measurements remain open. |

The production npm audit dropped from two findings to zero after upgrading PostCSS to 8.5.34 and resolving Next.js to that same version. See the [audit counts](reports/v3_final/frontend_dependency_audit.json) and [paired ML experiment](reports/v3_final/ML_EXPERIMENT.md).

Local verification passed 150 Python tests, 41 PostgreSQL/Redis tests, six browser journeys and the production frontend build. The Python advisory inventory identified unresolved dependency work. Hosted CI remains unverified for V3. [Test record](reports/v3_final/test_results.json) · [Dependency audit](docs/V3_DEPENDENCY_SECURITY.md)
