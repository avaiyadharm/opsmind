# OpsMind V4 engineering report

V4 starts from V3 revision ff980c3, whose hosted CI passed. This report covers locally implemented and measured changes. The [completion matrix](../docs/V4_COMPLETION_MATRIX.md) records the open gates.

| Domain | Result | Compared with earlier versions |
| --- | --- | --- |
| Distribution and database | Automatic diagnosis and document upload or reindex persist AI intents with the initiating database change. The worker's database completion guard deduplicates repeated deliveries. Terminal failures have audited, tenant-scoped replay. | V2 and V3 provided a durable outbox for analysis only. The V4 fault tests cover the new job paths. |
| Operating systems and DSA | Top-k process selection took 0.673 ms versus 1.341 ms for full sorting, a 49.8% reduction on the same 4,000 prebuilt rows. Offline agent insertion and retention pruning now use one SQLite transaction. | The microbenchmark measures selection only. V1 agent CPU and memory figures remain historical. |
| Security | The Python requirements audit reported eight advisories across Starlette and pytest after updating PyJWT, the multipart parser and PDF extraction, and removing unused orjson. A real PDF fixture passed ingestion, indexing and text retrieval. | V3 reported 102 advisories across six packages. The Python CI gate blocks new findings and allows the [documented exceptions](v4_final/python_audit_exceptions.json) until January 11, 2027. Applicability review and further upgrades remain open. |
| ML | There was no change when excluding labelled anomalies from validation calibration on the three existing NAB series. Each validation split already contained zero positive labels. | V3 temporal features and their measured false-positive trade-off remain the comparator. The [three-series comparison](v4_final/nab_detector_comparison.json) matched chronological splits and calibration for both detectors. On the ASG case, causal Isolation Forest detected the event after 18 h 40 min. Both robust z-score variants missed it. The evidence does not support promoting a detector. |
| PostgreSQL performance | Preliminary loopback test measured p95 3.73 s on V3 and 4.90 s on V4, with zero errors across 300 requests per revision. | The runs shared a busy laptop and overlapped other verification tasks. The result does not isolate a release performance effect and misses the latency target. Benchmark has no worker processing. |
| Deep learning | The deployed model and existing training strategy were not re-evaluated in this milestone. | V1 and V2 experiments remain historical. |
| RAG | The evaluation harness accepts external judgement manifests, checks their document IDs, and lets the caller set the retrieval budget. The bundled 30-query hashing hybrid Recall@5 was 0.9333. | The V2/V3 semantic result used another embedder. Independent V4 labels and an expanded corpus are open. |
| Generative AI | Historical V2 live-provider results reclassified by actual output source. Qwen authored 12 reports with 25% top-1 accuracy. The three deterministic fallbacks scored 100% on the same scenario set. | The previous mixed figure was 40%. This is a recomputation from saved cases. It adds no evidence about current live generation or independent cases. |
| Frontend | Organization admins can see failed AI jobs and schedule retries. | V3 showed analysis job status only. Seven Chromium journeys passed, including the new queue workspace. |
| DevOps and validation | See the [test record](v4_final/test_results.json). | Hosted run 3 applies to V3. V4 CI also exercises a fresh Compose stack. Kubernetes verification remains open. |

## Reproduction

Run `python scripts/benchmark_process_selection.py` for the isolated process selection comparison. Run `bash scripts/benchmark_postgres.sh reports/v4_final` with Docker and its PostgreSQL 16.6 image available. That benchmark uses a fresh loopback database, 100 agents, three bursts and disabled workers. It measures HTTP ingestion without asynchronous processing.

Run `python -m rag_engine.evaluation.evaluate --kb PATH --labels LABELS.json --embedding hashing --report-dir OUTPUT` to evaluate an external corpus. Labels map query text to relevant Markdown paths relative to the corpus. Run the NAB comparison with `python -m ml_engine.evaluation.public_series nab data/external/nab-cpu SERIES --temporal --normal-calibration`, and omit the calibration flag for the paired reference.

## Limitations

AI jobs hold a database transaction across provider and vector calls. PostgreSQL locks individual rows. SQLite can delay unrelated writes during long calls, so it remains a development configuration. Qdrant changes can precede a failed database commit and are rebuilt on retry. Full cross-store reconciliation, shard movement, queue capacity at scale and crash injection across every boundary remain open. The completed local tests provide no new production-scale, human-reviewed live diagnosis or independent model-accuracy result.
