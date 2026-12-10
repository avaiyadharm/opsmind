# Machine Learning & RAG Evaluation Methodology

All evaluation numbers in OpsMind are measured directly by `ml_engine/training/train.py`, `ml_engine/forecasting.py`, and `rag_engine/evaluation/evaluate.py` and persisted under `reports/`.

---

## 1. Anomaly Detection Evaluation (`ml_engine`)

### 1.1 Dataset & Leakage Prevention

- **Dataset**: `synthetic:opsmind-generator-v1` (31,692 rows across 4 virtual servers: `web-01`, `db-01`, `cache-01`, `worker-01`; 11.76% anomalous rows spanning CPU spikes, memory leaks, disk exhaustion, network surges, missing heartbeats, correlated incidents, and recovery).
- **Feature Engineering (`ml_engine/features/engineering.py`)**: 20 shared features computed identically during offline training and online inference (`cpu_usage`, `memory_usage`, `disk_usage`, `net_sent_log`, `net_recv_log`, `load_avg_1`, `process_count`, `cpu_roll_mean`, `cpu_roll_std`, `mem_roll_mean`, `mem_roll_std`, `cpu_roc`, `mem_roc`, `disk_roc`, `net_recv_roc`, `cpu_z`, `mem_z`, `net_recv_z`, `missing`, `gap_ratio`).
- **Temporal Leakage Prevention**:
  - `temporal_split()` splits *per server chronologically* (60% train / 20% validation / 20% test) — never random shuffling.
  - Z-score baselines (`s.shift(1).rolling(LONG)`) exclude the current point so an anomaly cannot mask itself.
  - Thresholds are calibrated on the validation split (max F1) and reported on the held-out test split.

### 1.2 Measured Results (`reports/ml_evaluation.md`)

| Model | Supervision | Precision | Recall | F1 | FPR | PR-AUC | Event Recall | Train (s) | Infer (ms/sample) |
|---|---|---|---|---|---|---|---|---|---|
| `zscore` | Unsupervised (fixed \|z\|≥3) | 0.6571 | 0.3744 | 0.4770 | 0.0142 | 0.6907 | 1.0 (8/8) | 0.012 | 0.00017 |
| `isolation_forest` | Unsupervised | 0.8192 | 0.8116 | 0.8154 | 0.0130 | 0.7497 | 1.0 (8/8) | 0.401 | 0.00728 |
| `one_class_svm` | Semi-supervised (normal-only fit) | 0.8586 | 0.8047 | 0.8307 | 0.0096 | 0.8144 | 1.0 (8/8) | 0.045 | 0.01176 |
| `autoencoder` | Semi-supervised (normal-only fit) | 0.8737 | 0.9977 | 0.9316 | 0.0105 | 0.9377 | 1.0 (8/8) | 4.301 | 0.00029 |

- **Online Default (`OPSMIND_ACTIVE_DETECTOR=isolation_forest`)**: Chosen because it is fully unsupervised (does not require pre-labelled normal training data in production) and has zero PyTorch runtime dependency.

---

## 2. Time-Series Forecasting (`ml_engine/forecasting.py`)

Evaluated on 1,547 held-out test windows (`lookback=36` samples = 3 min, `horizon=6` samples = 30s at 5s interval) for `cpu_usage` (`reports/forecast_evaluation.json`):

| Method | MAE | RMSE | Notes |
|---|---|---|---|
| **Persistence baseline** | **3.9224** | **7.5892** | Best overall on short-horizon CPU telemetry |
| Moving average baseline | 5.1779 | 9.8419 | Smooths high-frequency variations |
| PyTorch LSTM | 5.1364 | 10.7467 | 4.28 s training; does not beat persistence |

- **Engineering Verdict**: Because the LSTM did not beat the persistence baseline on held-out test windows, OpsMind retains the LSTM for research/evaluation and uses an interpretable `damped_trend_baseline` in `/api/v1/ml/forecasts`, clearly separated from real observations in the UI.

---

## 3. Hybrid RAG Retrieval Evaluation (`rag_engine`)

Evaluated across 30 labeled technical troubleshooting queries (`rag_engine/evaluation/dataset.json`) against 50 chunks from the bundled `knowledge_base/` (`k=5`):

### 3.1 Semantic Embeddings (`sentence-transformers/all-MiniLM-L6-v2`, 384-d, `reports/rag_evaluation_minilm.json`)

| Mode | Recall@5 | Precision@5 | MRR | NDCG@5 | Hit Rate | p50 Latency |
|---|---|---|---|---|---|---|
| `sparse` (BM25) | 0.9833 | 0.2800 | 0.9667 | 0.9542 | 1.0000 | 0.06 ms |
| `dense` (Qdrant cosine) | 1.0000 | 0.2867 | 0.9667 | 0.9727 | 1.0000 | 13.00 ms |
| `hybrid` (BM25 + Qdrant RRF) | **1.0000** | **0.2867** | **0.9833** | **0.9797** | **1.0000** | **14.54 ms** |
| `hybrid_rerank` (+ `ms-marco-MiniLM-L-6-v2`) | 1.0000 | 0.2867 | 1.0000 | 0.9946 | 1.0000 | 627.37 ms |

### 3.2 Offline Hashing Adapter (`hashing-384`, CI/offline fallback, `reports/rag_evaluation_hashing.json`)

| Mode | Recall@5 | Precision@5 | MRR | NDCG@5 | Hit Rate | p50 Latency |
|---|---|---|---|---|---|---|
| `sparse` (BM25) | 0.9833 | 0.2800 | 0.9667 | 0.9542 | 1.0000 | 0.04 ms |
| `dense` (Hashing cosine) | 0.8833 | 0.2467 | 0.8094 | 0.8096 | 0.9333 | 1.43 ms |
| `hybrid` (BM25 + Hashing RRF) | 0.9333 | 0.2667 | 0.9167 | 0.9014 | 0.9667 | 1.54 ms |

- **Takeaway**: Hybrid RRF improves ranking quality (MRR & NDCG@5) over either sparse or dense alone while keeping exact technical identifiers (`ETIMEDOUT`, `pg_wal`, `/proc/meminfo`) searchable via BM25; cross-encoder reranking pushes MRR to 1.000 at the cost of ~627 ms CPU latency, so it is toggleable via `OPSMIND_ENABLE_RERANKER`.
