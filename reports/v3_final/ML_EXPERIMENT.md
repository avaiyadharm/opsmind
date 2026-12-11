# Causal features on the NAB CPU pilot

Both runs use NAB revision ea702d75cc2258d9d7dd35ca8e5e2539d71f3140, seed 42, the chronological 60/20/20 split and the 99th percentile of validation scores. The candidate adds a first difference and residual against the previous span-12 exponential mean. Missing values are imputed using training statistics.

| Isolation Forest series | Point F1, native → temporal | False positives | First hit from labelled window start |
| --- | ---: | ---: | --- |
| EC2 24ae8d | 0.0341 → 0.0571 | 2 → 6 | 7h 15m and 8h 20m → 7h 15m and 0m |
| EC2 825cc2 | No positive labels in test | 13 → 9 | No labelled window |
| Auto Scaling misconfiguration | 0.0013 → 0.0066 | 0 → 10 | 101h 40m → 18h 40m |

On EC2 24ae8d the native detector marked 7 of 402 labelled observations. On the misconfiguration series it marked 1 of 1,499. Counting a window as detected after a single hit masks weak point recall and late alerts. Absolute level alone offers limited context for a change. Causal features captured more labelled points, with different false-positive costs by series. Robust Z-score improved point F1 on EC2 24ae8d, retained both long event delays, and missed the misconfiguration window.

These series were already examined in V2. Treat this as an ablation on an existing pilot. The thresholds and methods need independent confirmation before promotion. Use `python -m ml_engine.evaluation.public_series nab data/external/nab-cpu SERIES --temporal` and omit `--temporal` for the paired native run.
