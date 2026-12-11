# OpsMind V2 evaluation

Baseline revision `868d818`. This report covers the implemented V2 milestone. [The progress tracker](../V2_PROGRESS.md) records the remaining work.

## Changes and results

| Experiment | Baseline | V2 result |
| --- | ---: | ---: |
| Irregularly sampled synthetic ramp mean delay, 20 seeds | 170.66 s | 94.23 s |
| Irregular ramp slope MAE | 2.4304 percentage points/min | 0.0162 percentage points/min |
| Interrupted synthetic streams with a trend signal | 20/20 | 0/20 |
| Regular five-second ramp mean delay | 91.0 s | 91.0 s |
| Trend episodes on saved, unlabelled Mac telemetry | 0 in 653 rows | 0 in 653 rows |
| SQLite HTTP ingestion p95, 100 agents in three bursts | 1,949.73 ms | 1,832.09 ms |
| HTTP ingestion errors in those bursts | 0/300 | 0/300 |
| CPU spike confirmation in the HTTP benchmark harness | 10 s | 10 s |
| Semantic hybrid Recall@5, 30 authored queries | 1.00 | 1.00 |

The ramp experiments isolate trend detection. They preserve the prior rise and fit thresholds. The 30-second target was missed on this signal. Simulated interruption cases model flat observations separated by unobserved increases. The test corpus was created with the implementation. The SQLite ingestion benchmark excluded workers, and its latency exceeded the API target. It is separate from the prior PostgreSQL measurements. These single-run timings carry no variance estimate.

The V2 retrieval run compared full and adaptive reranking on the same set of 30 queries. Full and adaptive each measured Recall@5 and MRR of 1.00. Median latency was 830 ms for full reranking, 727 ms for adaptive reranking and 19 ms for hybrid search. That result supports offering adaptive mode as an option. It does not establish performance on an independent, larger corpus.

## Public telemetry and model evaluation

The three NAB CPU series used the upstream label windows. Each detector uses training-only missing-value handling and a fixed validation-score quantile. These native-feature experiments do not use the deployed multivariate model. Both detectors are research comparisons.

| NAB series | Held-out events | Isolation Forest point F1 | Robust Z-score point F1 | Events detected, IF / Z-score |
| --- | ---: | ---: | ---: | ---: |
| EC2 CPU 24ae8d | 2 | 0.0341 | 0.0341 | 2 / 2 |
| EC2 CPU 825cc2 | 0 | 0.0000 | 0.0000 | 0 / 0 |
| Auto Scaling misconfiguration | 1 | 0.0013 | 0.0000 | 1 / 0 |

Held-out events can be detected despite missing most labelled points. For EC2 CPU 24ae8d, Isolation Forest's first hits were 26,100 and 30,000 seconds after the starts of the labelled windows. The event-free split provides no recall estimate. V1's 0.771 synthetic Isolation Forest F1 reproduced on its original generated dataset. There is no measured evidence for promoting a new detector. See [dataset protocol and source](../docs/V2_DATASETS.md).

## Forecast comparison

A rolling-origin synthetic comparison evaluated persistence, moving average, EWMA and damped trend at 5, 30 and 60 seconds across three seeds. Mean CPU MAE over the nine horizon/seed combinations was 3.90 percentage points for persistence and 4.13 for damped trend. Mean memory MAE was 0.75 for EWMA and 0.80 for persistence. The validation splits selected different methods across runs. This supports further evaluation by metric before changing the production forecaster. [Raw forecast evaluation](v2_final/forecast_sweep.json)

## Reliability and evidence verification

- Ingestion creates the analysis work record in the same PostgreSQL or SQLite transaction as telemetry. Test cases cover rollback, queue backpressure, ambiguous publication, a lost broker publication and repeat delivery.
- The worker commits application effects alongside its analysis completion marker and model checkpoint. A restarted detector matches the uninterrupted reference in a replay test. The terminal failure record lets later batches proceed.
- Redis claims, expiry recovery, delayed retries and dead-letter moves use atomic operations and delivery ownership tokens.
- The tenant-scoped queue view uses the database. Knowledge search revalidates its local cache against the tenant's indexed documents.
- The assistant verifies exact excerpts against the current evidence presented to the model. Source type rules keep historical and reference excerpts distinct from current observations. Hypotheses need a current evidence reference and remain explicitly unverified. Scripted-model tests reject unsupported values and history-only claims.
- Rule-first incident routing is optional and defaults off. The rule route requires one qualifying hypothesis, a current metric and a second current evidence type. This routing has regression coverage and still needs a latency and quality study with a live model.
- OpenTelemetry SDK tests verify parent and child spans across HTTP ingestion, database outbox publication and worker processing. Live collector operation and export performance remain unmeasured.

## Verification

The broad SQLite regression suite passed 148 tests with six Redis-specific skips and 82% coverage. The final targeted rerun passed 12 tests for analysis delivery, tracing and dataset tooling. The final PostgreSQL and Redis suite passed 42 cases. The Next.js production build, frontend formatting, lint and typing, and six Playwright journeys passed. The backend image built and its packaged migrations applied successfully in a temporary container. The updated CI workflow passed static validation with Actionlint. An isolated Docker Compose run reported seven healthy services, a successful readiness response, and a working frontend login route.

## Reproduction and limits

See [V1 baseline](v2_baseline/BASELINE_REPORT.md), [environment](v2_baseline/environment.json), [trend replay](v2_final/trend_replay.json), [NAB reports](v2_final), [RAG metrics](v2_final/rag_evaluation_minilm.json), and [V2 HTTP run](v2_final/system_metrics.json).

Use `python -m ml_engine.evaluation.trend_replay`, `python -m ml_engine.evaluation.public_series` and `rag_engine.evaluation.evaluate.run(..., report_dir=...)` for the measured experiments. The trend replay uses seeds 7000–7019 and the NAB native-feature Isolation Forest uses seed 42. Repeat the V2 HTTP run with `python scripts/benchmark.py --ingest-only --output-dir reports/v2_final`. Use the provided test and Compose scripts against disposable local services.

Hosted CI, Kubernetes, a realistic large-corpus RAG evaluation, current Ollama quality, model promotion and production load qualification are open. The project still needs controlled testing for worker and broker failover in a deployed cluster. The historical Redis throughput, WebSocket fan-out and PostgreSQL query timings were not remeasured in this milestone.
