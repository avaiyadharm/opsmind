# ML evaluation methodology and results

Everything here is reproducible and was measured on the development machine (macOS x86_64, Python 3.11):

| Report | Command |
|---|---|
| `reports/ml_evaluation.{json,md}` | `python -m ml_engine.training.train` |
| `reports/diagnosis_evaluation.{json,md}` | `python -m ai_engine.evaluation.evaluate_diagnosis --detector isolation_forest` |
| `reports/real_telemetry_evaluation.{json,md}` | `python -m ml_engine.evaluation.real_telemetry data/raw/real_macbook_metrics.csv` |
| `reports/detector_comparison.md` | all three, for every detector |
| `reports/forecast_evaluation.json` | `python -m ml_engine.forecasting` |

## Data sources (labelled)
| Source | What | Labels |
|---|---|---|
| `synthetic:opsmind-generator-v1` | 4 server profiles × 8,000 samples at 5 s (seed 42); injected CPU spikes, memory leaks, disk fill, network spikes, correlated anomalies, missing heartbeats; recovery after each | yes (per sample) |
| `real:real_macbook_metrics.csv` | 653 samples (0.91 h observed) collected by the OpsMind agent from this authorised development Mac during normal work (builds, tests, Docker) | **no** |
| Public datasets | not used — none was downloaded for this project | — |

## Protocol (offline)
1. Clean: dedupe, order, validate ranges, forward-fill ≤ 3, missing flags, sampling gaps.
2. **Scale-free features** (percentages, rates of change, rolling stats, per-server z-scores of CPU/memory/disk/
   network/load/process count, gap ratio). Trailing windows only — no look-ahead (tested).
3. Temporal split per server: 60 / 20 / 20.
4. Threshold: maximise F1 on validation subject to FPR ≤ 1 % (z-score baseline: fixed |z| ≥ 3).
5. Report on the untouched test split: precision, recall, F1, FPR, PR-AUC, confusion matrix, event recall,
   detection latency, train and inference time.

## Online protocol (scenario evaluation)
Each scenario × 5 seeds is streamed sample by sample through the **production online detector** (same NumPy
features, 2-sample debounce, per-host baselining with a 360-sample warm-up; scenario onset at sample 400), then
through the full diagnosis workflow with hybrid retrieval over the bundled knowledge base. False alarms are
counted on 69 server-hours of healthy synthetic telemetry.

## Results

### Offline (synthetic test split)
| Model | Precision | Recall | F1 | FPR | PR-AUC |
|---|---|---|---|---|---|
| z-score baseline | 0.551 | 0.377 | 0.448 | 0.022 | 0.624 |
| **Isolation Forest (online default)** | 0.823 | 0.726 | 0.771 | 0.011 | 0.699 |
| One-Class SVM | 0.869 | 0.970 | 0.917 | 0.011 | 0.855 |
| Autoencoder (PyTorch) | 0.831 | 0.947 | 0.885 | 0.014 | 0.927 |

### All three views (from `reports/detector_comparison.md`)
| Detector | Offline F1 | Scenarios detected | Memory-leak delay | Disk-fill delay | Synthetic false alarms/server-h | Real alarms/h fleet threshold | Real alarms/h per-host baseline |
|---|---|---|---|---|---|---|---|
| Isolation Forest | 0.771 | 96 % | 110 s | 5 s | 0 | 20.9 | **4.9** |
| One-Class SVM | 0.917 | 100 % | 33 s | 5 s | 0 | 46.3 | 7.4 |
| Autoencoder | 0.885 | 100 % | 27 s | 5 s | 0.1 | 5.5 | 7.4 |
| z-score | 0.448 | 100 % | 27 s | 5 s | 0 | 14.3 | 4.9 |

CPU spikes, network spikes and correlated anomalies are detected within 5–10 s by every detector.

## What we learned (and changed) by measuring

1. **Max-F1 thresholds were too noisy live** → FPR ≤ 1 % constraint (Isolation Forest FPR 4.7 % → 1.3 %).
2. **Raw `gap_seconds` flagged compressed-time telemetry** → interval-relative `gap_ratio`.
3. **Gradual disk fills were missed** (3/5 detected, 88 s mean) by the diagnosis evaluation → added `disk_z`
   (5/5 detected at 5 s).
4. **Synthetic "normal" is too clean to rank detectors by false alarms** — every detector raised 0 false
   alarms on 69 synthetic server-hours. Real telemetry was needed.
5. **Fleet-trained models over-alarm on an unseen host** (Isolation Forest ~30 alarms/h on this Mac with
   absolute-scale features). Two fixes, both measured:
   * scale-free features (absolute process counts / byte rates / load removed): IF 29.8 → 20.6 alarms/h on the
     same first 315 real samples;
   * **per-host baselining** (threshold = max(fleet threshold, host's own 99.5th-percentile score) after
     a 30-minute warm-up; sustained anomalies held out of the baseline): IF 21 → 4.9 alarms/h, OCSVM 46 → 7.4.
   The two Isolation Forest alarms remaining after warm-up both correspond to real events on this machine:
   Docker Desktop crashing (CPU 76 %, memory dropping 54 → 45 %) and the laptop waking from sleep.
6. **Trade-off**: baselining and scale-free features made Isolation Forest slower on slow memory leaks
   (110 s mean, 350 s worst) — a gradual ramp needs longer to clear a host-specific bar.
7. **Slow leaks need a trend detector, not a better point model.** During a slow leak every single sample
   looks normal. `ml_engine/trend.py` fits a least-squares line to the last 3 minutes of memory/disk and
   fires on a steady (R² ≥ 0.8), large (≥ 3 pts) and host-unusual climb. Window chosen by
   `python -m ml_engine.evaluation.trend_sweep` (`reports/trend_sweep.json`):

   | Window | Leaks detected | Mean / worst delay | Trend false alarms (27.8 synthetic server-h) | Trend alarms on real data |
   |---|---|---|---|---|
   | 2 min | 5/5 | 54 s / 70 s | 0 | 1 |
   | **3 min (default)** | 5/5 | **58 s / 90 s** | 0 | 0 |
   | 5 min | 5/5 | 70 s / 150 s | 0 | 0 |
   | none (Isolation Forest only) | 5/5 | 110 s / 350 s | — | — |

   Slow-leak detection still exceeds the 30 s target; abrupt anomalies are detected in 5–10 s.

## Why Isolation Forest is still the online default
It is fully unsupervised (One-Class SVM and the autoencoder were fit on rows *labelled* normal, which a real
fleet does not have), needs no PyTorch at runtime, and has among the lowest real-data alarm rates with
baselining. One-Class SVM wins on synthetic offline metrics but is the worst on real data before baselining.
The online algorithm is configurable (`OPSMIND_ACTIVE_DETECTOR`).

## Caveats
* Real data is short (0.91 h observed, ~0.4 h after warm-up) and unlabelled: real alarm rates are indicative only.
* Scenario root-cause accuracy (100 % top-1 for Isolation Forest) is optimistic: the rules diagnoser and the
  simulator's log/process models were written by the same author.
* No public infrastructure dataset was evaluated.

## Forecasting (CPU, horizon 6 × 5 s, 1,547 test windows)
| Method | MAE | RMSE |
|---|---|---|
| Persistence | **3.92** | **7.59** |
| Moving average (12) | 5.18 | 9.84 |
| LSTM (1×32) | 5.14 | 10.75 |

The LSTM does not beat persistence on this data, so it is kept for research only; the dashboard forecast uses
a damped-trend baseline and is labelled as a forecast.

## V2 independent-data pilot

See the [NAB protocol](V2_DATASETS.md) and [V2 results](../reports/OPSMIND_V2_FINAL_REPORT.md). A fixed validation quantile and later held-out windows exposed weak point-level recall on third-party CPU data. The production detector selection remains based on the previously validated operating point. Synthetic ramp replay measures timestamp handling separately from anomaly model accuracy.
