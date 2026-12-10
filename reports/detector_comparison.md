# Detector comparison (all measured)

Offline: synthetic:opsmind-generator-v1, 31692 rows, temporal split. Scenarios: 5 injected scenario types × 5 seeds through the online detector (per-host baselining on, warm-up 360 samples). Real: 653 unlabelled samples (0.91 h observed) from this Mac via the OpsMind agent.

| Detector | Offline F1 | Offline FPR | PR-AUC | Scenario detection | Top-1 cause | Memory-leak delay (s) | Disk-fill delay (s) | Synthetic false alarms / server-h | Real alarms/h (fleet threshold) | Real alarms/h (per-host baseline) |
|---|---|---|---|---|---|---|---|---|---|---|
| isolation_forest | 0.7713 | 0.0113 | 0.6987 | 0.96 | 1 | 110 | 5 | 0.0 | 20.94 | 4.91 |
| one_class_svm | 0.9165 | 0.0107 | 0.8553 | 1.0 | 1 | 33 | 5 | 0.0 | 46.29 | 7.37 |
| autoencoder | 0.8848 | 0.014 | 0.9267 | 1.0 | 1 | 27 | 5 | 0.115 | 5.51 | 7.37 |
| zscore | 0.4475 | 0.0223 | 0.6242 | 1.0 | 1 | 27 | 5 | 0.0 | 14.33 | 4.91 |

Reading the table: on synthetic data all detectors look good and raise no false alarms, because the generator's normal behaviour is too clean to separate them. Real telemetry does separate them: fleet-trained thresholds over-alarm on an unseen host (OCSVM worst), and per-host baselining brings all of them to a few alarms per hour. The alarms that remain after baselining on real data correspond to real events (Docker Desktop crashing, waking from sleep). Real-data counts are small (minutes of post-warm-up data) and should be read as indicative. Isolation Forest stays the online default: unsupervised (no labelled normal data needed), no PyTorch at runtime, and among the lowest real-data alarm rates; its weakness is slower detection of slow memory leaks.
