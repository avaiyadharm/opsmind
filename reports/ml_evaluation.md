# Anomaly detection evaluation (measured)

Generated: 2026-12-06T16:59:00.734784+00:00  
Dataset: `synthetic:opsmind-generator-v1` — 31692 rows, 4 servers, 11.76% anomalous  
Hardware: macOS-26.6.2-x86_64-i386-64bit / Python 3.11.15

| Model | Precision | Recall | F1 | FPR | PR-AUC | Event recall | Mean detect latency (s) | Train (s) | Infer (ms/sample) |
|---|---|---|---|---|---|---|---|---|---|
| zscore | 0.551 | 0.3767 | 0.4475 | 0.0223 | 0.6242 | 1.0 (8/8) | 4.4 | 0.014 | 0.00012 |
| isolation_forest | 0.8232 | 0.7256 | 0.7713 | 0.0113 | 0.6987 | 1.0 (8/8) | 0.6 | 0.466 | 0.00693 |
| one_class_svm (best F1) | 0.8688 | 0.9698 | 0.9165 | 0.0107 | 0.8553 | 1.0 (8/8) | 0.0 | 0.054 | 0.01599 |
| autoencoder | 0.8306 | 0.9465 | 0.8848 | 0.014 | 0.9267 | 1.0 (8/8) | 0.0 | 4.589 | 0.00047 |

## Confusion matrices (test split)

- **zscore**: TN=5779 FP=132 FN=268 TP=162
- **isolation_forest**: TN=5844 FP=67 FN=118 TP=312
- **one_class_svm**: TN=5848 FP=63 FN=13 TP=417
- **autoencoder**: TN=5828 FP=83 FN=23 TP=407

## Notes

- Synthetic labelled data; results do not represent production performance.
- Thresholds chosen on validation split, metrics reported on unseen test split.
- z-score baseline uses fixed |z|>=3 threshold (no tuning).
- Autoencoder and One-Class SVM are fit on rows labelled normal (semi-supervised); Isolation Forest and z-score are fit on all training rows (unsupervised), so the comparison favours the semi-supervised models, which need labelled normal data in practice.
