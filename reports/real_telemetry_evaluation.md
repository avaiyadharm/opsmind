# Detectors on real telemetry (unlabelled)

Source: real:real_macbook_metrics.csv (OpsMind agent, authorised development machine, unlabelled)  
653 samples over 0.91 h observed (1 outage(s) > 60 s excluded) · CPU mean 21.21 % (max 95.3) · memory mean 53.27 %
Per-host baselining warm-up: 360 samples (30 min); 'with baselining' counts alarms after warm-up only.

| Detector | Alarms/h fleet threshold | Alarms/h with per-host baselining | Triggered by (fleet threshold) |
|---|---|---|---|
| autoencoder | 5.51 (5) | 7.37 (3) | cpu, disk, network |
| isolation_forest | 20.94 (19) | 4.91 (2) | cpu, network, processes |
| one_class_svm | 46.29 (42) | 7.37 (3) | cpu, disk, memory, network, processes |
| zscore | 14.33 (13) | 4.91 (2) | memory, network, telemetry_gap |

Alarms on real data are not necessarily false: they are listed in the JSON report for manual review.
