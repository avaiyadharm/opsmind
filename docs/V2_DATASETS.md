# External anomaly datasets

The independent pilot uses three CPU series from the [Numenta Anomaly Benchmark](https://github.com/numenta/NAB) at revision `ea702d75cc2258d9d7dd35ca8e5e2539d71f3140`. The download script fetches only those series, their shared label windows, and the upstream license. Data stay under the Git-ignored `data/external/` directory.

```sh
bash scripts/fetch_nab_cpu.sh data/external/nab-cpu
.venv/bin/python -m ml_engine.evaluation.public_series nab data/external/nab-cpu realAWSCloudwatch/ec2_cpu_utilization_24ae8d.csv
```

The pilot fits on the first 60% of each series, calibrates the 99th percentile of anomaly scores on the next 20%, and evaluates on the final 20%. The training median handles missing values. NAB's published windows supply the labels, including both endpoints. Reported point and event metrics use the OpsMind protocol. Each series is scored separately in its native dimensions. The pipeline creates no registry artifacts and cannot promote a model.

- [Server Machine Dataset](https://github.com/NetManAIOps/OmniAnomaly/tree/master/ServerMachineDataset) keeps its published test split. The last fifth of its training series is used for calibration. Report delay in samples.
- [SKAB](https://github.com/waico/SKAB) uses native timestamped sensors. The adapter leaves change-point flags out of the model inputs and uses the anomaly column as the label.
- Yahoo S5 accepts local exports with common field names. Its numeric timestamps may be ordinal, so the evaluator reports sample latency. Check the [Yahoo Webscope access terms](https://webscope.sandbox.yahoo.com/catalog.php?datatype=s&did=70) before acquiring or sharing records.

Adapters for SMD, SKAB and Yahoo have fixture tests. Upstream evaluations remain pending. Existing Mac data are unlabelled. A measured alarm count from that stream cannot establish a false-positive rate.

## Review labels for authorized host telemetry

Use an opaque alias per host and keep its mapping in a private operator inventory. The utility stores UTC intervals in a separate Git-ignored SQLite database. Intervals are treated as start-inclusive and end-exclusive. Identical annotations are idempotent. Overlapping annotations can reflect different judgements and should be reviewed before evaluation.

```sh
python -m ml_engine.datasets.annotations add host-a 2026-12-08T09:00:00Z 2026-12-08T09:10:00Z expected_workload
python -m ml_engine.datasets.annotations list host-a
```

Use normal work and idle periods when planning a 24-hour, 72-hour or seven-day capture. The existing agent collects only from explicitly enrolled hosts. Ask the operator to authorize each capture and review workload, maintenance and sleep intervals. Keep raw observations and labels private. Apply a retention period consistent with the operator's policy.
