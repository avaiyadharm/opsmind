# OpsMind V2 initial audit

Baseline checkout `868d818`, on main. Reproduction records live in `reports/v2_baseline`. The December 9 reports remain the historical reference.

| Area | Evidence in the checkout | Impact and priority |
|---|---|---|
| Agent | `agent/monitor.py` dispatches collectors to a thread pool and uses a bounded queue plus SQLite. | Real collection and buffering exist. Long-duration and multi-host validation need operator-approved data. |
| Training | `ml_engine/training/train.py` splits chronologically per server, fits scalers with training data and calibrates with validation labels. It activates every newly trained version of each algorithm. | Offline comparisons have different supervision levels. Promotion needs an independent validation gate. |
| Online features | `ml_engine/features/online_features.py` sorts and deduplicates rows. `ml_engine/online.py` separately advances debounce and calibration for each delivery. | Replayed or late events can advance the detector a second time. Pending scores grow throughout sustained alarms. |
| Worker warm-up | `analysis_service.analyze_metrics` fetches the newest rows excluding current IDs, even if their timestamps follow the batch. | Queued backlogs can introduce future knowledge during replay. The second query selects event IDs without a server predicate. |
| Trend | `ml_engine/trend.py` fits values against consecutive indices and converts using the configured interval. | Outages can look like a continuous climb. Actual elapsed time is absent from incident evidence. |
| Ingestion and jobs | `services/ingestion.py` commits metric rows before publishing analysis jobs. On a full queue it records a dropped-analysis counter. `workers/queue.py` moves jobs from ready to inflight in two Redis operations. | Both boundaries can lose work. Duplicate submissions can repeat side effects because the code preselects IDs before inserting. |
| RAG | `rag_engine/pipeline.py`, `retrieval/fusion.py` and `evaluation/evaluate.py` implement indexed retrieval, RRF and document-level evaluation. | Thirty self-authored queries provide limited independent validation. Local Qdrant timings exclude server/network overhead. |
| Diagnosis | `ai_engine/assistant.py:check_citations` checks citation identifiers. `ai_engine/evaluation/evaluate_diagnosis.py` scores scenario outputs including fallbacks. | A valid citation does not establish claim support. Historical deterministic accuracy and small-model accuracy are scenario-specific. |
| UI and deployment | `frontend/hooks/useLive.ts` reconnects a shared authenticated socket. Its default URL includes port 8000. Compose sets a localhost CORS origin. | Remote TLS deployments require explicit routing configuration. |
| Storage and tests | Three migrations exist including `0003_logs_trigram_search`. `backend/tests/conftest.py` drops the public schema on the configured PostgreSQL test database. | Use a disposable database only. PROGRESS.md's count of two migrations is stale. |
| Operations | CI defines separate Python, PostgreSQL/Redis, frontend, Playwright and Docker jobs. Dependency audits are advisory. Kubernetes manifests include probes and resource configuration. | Hosted CI and cluster operation require separate evidence. The local Docker socket was unavailable during inspection. |

Further review needed: practical impact of duplicate worker delivery, large-corpus tenant filtering latency, load under shard reassignment and operator-reviewed false alarms. The project already tracks a real-metrics CSV. Obtain publication consent before sharing any further private samples.
