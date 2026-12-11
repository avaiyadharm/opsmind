# OpsMind V2 progress

Baseline revision `868d818`. Current branch has local edits. The configured GitHub remote is `avaiyadharm/opsmind`.

## Implemented

| Area | Change | Main locations |
| --- | --- | --- |
| Baselines | Reproduced the local test, build, detection, retrieval, diagnosis and HTTP benchmarks. Preserved historical artifacts. | `reports/v2_baseline` |
| ML | Regress on observation times, reset trend continuity on gaps, cap calibration buffers, ignore replayed timestamps and restore validated model-versioned checkpoints. | `ml_engine/trend.py`, `online.py`, `checkpoint.py` |
| Public data | Four local adapters, an operator annotation tool, a pinned NAB subset and native-scale Isolation Forest and robust-Z comparisons. | `ml_engine/datasets`, `scripts/fetch_nab_cpu.sh`, `reports/v2_final` |
| RAG | Adaptive reranking, tenant-filtered deletion, document type filters before sparse top-K, per-call timings and cross-process index visibility. | `rag_engine/pipeline.py`, `backend/app/services/knowledge_service.py` |
| AI | Typed claim validation, strict extractive evidence checks, source categories, unverified hypotheses and optional rule-first routing. | `ai_engine/claims.py`, `assistant.py`, `diagnosis.py` |
| Distributed processing | Transactional analysis outbox, publish reconciliation, guarded completion, Redis ownership and atomic transitions. | `backend/app/workers`, migrations 0004–0008 |
| Operations | Same-origin WSS, configurable Compose origins, locally bundled Latin fonts, organization-specific analysis status and optional trace context. | Next configuration, admin API, Docker files, migration 0007 |
| Documentation | Audit, phased plan, dataset provenance, deployment guide, measured report and eight fresh demo screenshots. | `docs/V2_*`, `reports/OPSMIND_V2_FINAL_REPORT.md` |

## Verification

- Full local regression sweep passed 148 tests at 82% coverage before the last retention and label-tool changes. The final focused rerun passed 12 tests across those paths and trace propagation.
- PostgreSQL/Redis suite passed 42 tests, including migrations through 0008. Isolated Playwright passed all six browser scenarios. Screenshot capture used the simulated demo.
- Ruff, mypy, frontend lint and formatting, TypeScript checks, Next.js production build, and Actionlint passed locally. The rebuilt backend container applied the packaged migrations on temporary SQLite. An isolated Compose run brought all seven services up healthy.

## Remaining work

- **ML evaluation and tuning.** Add operator-reviewed longer multi-host telemetry. Run the other adapters against approved upstream datasets. Calibrate per-host cadence, evaluate drift and compare prospective model challengers before promotion. Forecasting has a synthetic rolling-origin comparison. Real-workload forecasting and broader feature ablations remain open.
- **Independent RAG and AI evaluations.** Acquire a larger, permitted corpus and reviewer-labelled failure cases. Compare semantic encoders and reranker policies. Benchmark live model accuracy, grounding, latency and response validity separately from fallback. The 30-query evaluation leaves the 200-query target open.
- **Production reliability and performance.** Add durable diagnosis and indexing publication, test broker failover and shard reassignment, profile PostgreSQL ingestion and worker throughput, validate database partitioning against actual retention work, and repeat 200+ agent and 500-client load. Extend tracing beyond analysis and validate export to a collector.
- **Deployment.** Run hosted GitHub Actions and a Kubernetes deployment after authorization. Verify the deployment under realistic permissions before exposing a demo.
- **Authorization.** The small pinned NAB download was authorized. New private collection, large downloads, external deployment and pushes each need the operator's authorization.

Review measured results and test scope in the [V2 report](reports/OPSMIND_V2_FINAL_REPORT.md). The initial audit and plan are under `docs/V2_INITIAL_AUDIT.md` and `docs/V2_OPTIMIZATION_PLAN.md`.
