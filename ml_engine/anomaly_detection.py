"""Anomaly detection strategies (Strategy pattern).

All strategies share one contract:
    fit(X_train)            unsupervised / semi-supervised training
    score(X) -> ndarray     higher = more anomalous
    calibrate(X_val, y_val) choose decision threshold on *validation* data (max F1)
    predict(X)              score >= threshold
    explain(x)              top contributing metrics for one observation

Scores are *not* probabilities. Thresholds are tuned, not taken from
``contamination`` (which is a modelling assumption, not a measured anomaly rate).
"""

from __future__ import annotations

import abc
import time
from pathlib import Path
from typing import Any, ClassVar

import joblib
import numpy as np
from sklearn.ensemble import IsolationForest
from sklearn.metrics import precision_recall_curve
from sklearn.preprocessing import RobustScaler, StandardScaler
from sklearn.svm import OneClassSVM

from ml_engine.features.engineering import FEATURE_TO_METRIC, FEATURES

EXPLAIN_MIN_DEVIATION = 3.0  # robust z; weaker deviations are not reported as contributors


def best_f1_threshold(scores: np.ndarray, y: np.ndarray, max_fpr: float = 0.01) -> float:
    """Threshold maximising F1 on validation data subject to FPR <= max_fpr.

    Operating constraint: at 1 sample / 5 s per server, a 5% point-wise FPR would page
    operators constantly, so we trade a little recall for a bounded false-positive rate.
    """
    if y.sum() == 0:
        return float(np.quantile(scores, 1 - max_fpr))
    p, r, t = precision_recall_curve(y, scores)
    f1 = 2 * p[:-1] * r[:-1] / np.clip(p[:-1] + r[:-1], 1e-12, None)
    neg = scores[y == 0]
    fpr = np.array([(neg >= th).mean() for th in t])
    f1 = np.where(fpr <= max_fpr, f1, -1)
    i = int(np.nanargmax(f1)) if len(t) else 0
    return float(t[i]) if len(t) and f1[i] >= 0 else float(np.quantile(neg, 1 - max_fpr))


class AnomalyDetectionStrategy(abc.ABC):
    name: ClassVar[str]
    algorithm: ClassVar[str]

    def __init__(self, features: list[str] | None = None, **params: Any) -> None:
        self.features = features or list(FEATURES)
        self.params = params
        self.threshold: float | None = None
        self.scaler = RobustScaler()
        self.fitted = False
        self.train_seconds = 0.0

    # robust per-feature centre/scale is also used for explanations
    def _prep(self, X: np.ndarray, fit: bool = False) -> np.ndarray:
        return self.scaler.fit_transform(X) if fit else self.scaler.transform(X)

    def fit(self, X: np.ndarray) -> AnomalyDetectionStrategy:
        t0 = time.perf_counter()
        self._fit(self._prep(X, fit=True))
        self.fitted = True
        self.train_seconds = time.perf_counter() - t0
        return self

    def score(self, X: np.ndarray) -> np.ndarray:
        return self._score(self._prep(X))

    def calibrate(self, X_val: np.ndarray, y_val: np.ndarray) -> float:
        self.threshold = best_f1_threshold(self.score(X_val), y_val)
        return self.threshold

    def predict(self, X: np.ndarray) -> np.ndarray:
        if self.threshold is None:
            raise RuntimeError("threshold not calibrated")
        return (self.score(X) >= self.threshold).astype(int)

    def explain(self, x: np.ndarray, top_k: int = 3) -> list[dict[str, Any]]:
        """Rank features by robust z-distance from the training distribution and
        aggregate to raw metrics. Model-agnostic and cheap (not SHAP)."""
        z = np.abs(self._prep(x.reshape(1, -1))[0])
        per_metric: dict[str, float] = {}
        for f, v in zip(self.features, z, strict=False):
            m = FEATURE_TO_METRIC.get(f, f)
            per_metric[m] = max(per_metric.get(m, 0.0), float(v))
        ranked = sorted(per_metric.items(), key=lambda kv: kv[1], reverse=True)[:top_k]
        return [{"metric": m, "deviation": round(v, 2)} for m, v in ranked if v >= EXPLAIN_MIN_DEVIATION]

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        joblib.dump(self, path)

    @staticmethod
    def load(path: Path, trusted_root: Path) -> AnomalyDetectionStrategy:
        """joblib == pickle: only load artifacts we produced, from inside the model dir."""
        path, root = path.resolve(), trusted_root.resolve()
        if root not in path.parents:
            raise PermissionError(f"refusing to load model outside {root}: {path}")
        obj = joblib.load(path)
        if not isinstance(obj, AnomalyDetectionStrategy):
            raise TypeError("artifact is not an AnomalyDetectionStrategy")
        return obj

    @abc.abstractmethod
    def _fit(self, X: np.ndarray) -> None: ...

    @abc.abstractmethod
    def _score(self, X: np.ndarray) -> np.ndarray: ...


class ZScoreStrategy(AnomalyDetectionStrategy):
    """Interpretable baseline: max |robust z| across a few core features.
    Needs no training beyond estimating median/IQR (works 'untrained' online too)."""
    name, algorithm = "zscore", "robust_zscore"
    CORE = ["cpu_z", "mem_z", "disk_z", "net_recv_z", "net_sent_z", "cpu_usage", "memory_usage", "disk_usage", "disk_roc", "mem_roc", "gap_ratio"]

    def _fit(self, X: np.ndarray) -> None:
        self._idx = [self.features.index(f) for f in self.CORE if f in self.features]

    def _score(self, X: np.ndarray) -> np.ndarray:
        return np.abs(X[:, self._idx]).max(axis=1)

    def explain(self, x: np.ndarray, top_k: int = 3) -> list[dict[str, Any]]:
        z = np.abs(self._prep(x.reshape(1, -1))[0])
        per_metric: dict[str, float] = {}
        for i in self._idx:
            m = FEATURE_TO_METRIC.get(self.features[i], self.features[i])
            per_metric[m] = max(per_metric.get(m, 0.0), float(z[i]))
        ranked = sorted(per_metric.items(), key=lambda kv: kv[1], reverse=True)[:top_k]
        return [{"metric": m, "deviation": round(v, 2)} for m, v in ranked if v >= EXPLAIN_MIN_DEVIATION]

    def calibrate(self, X_val: np.ndarray, y_val: np.ndarray) -> float:
        # keep the baseline honest: a conventional fixed threshold (|z| >= 3)
        self.threshold = float(self.params.get("threshold", 3.0))
        return self.threshold


class IsolationForestStrategy(AnomalyDetectionStrategy):
    """Isolation Forest: anomalies are isolated in fewer random splits, so their
    average path length across trees is shorter. score = -decision_function."""
    name, algorithm = "isolation_forest", "isolation_forest"

    def _fit(self, X: np.ndarray) -> None:
        self.model = IsolationForest(
            n_estimators=self.params.get("n_estimators", 200),
            max_samples=self.params.get("max_samples", 512),
            contamination=self.params.get("contamination", "auto"),
            random_state=self.params.get("seed", 42), n_jobs=-1)
        self.model.fit(X)

    def _score(self, X: np.ndarray) -> np.ndarray:
        return -self.model.score_samples(X)


class OneClassSVMStrategy(AnomalyDetectionStrategy):
    """RBF One-Class SVM: learns a boundary around normal data. O(n²) training,
    so we train on a random subsample."""
    name, algorithm = "one_class_svm", "one_class_svm"

    def _fit(self, X: np.ndarray) -> None:
        rng = np.random.default_rng(self.params.get("seed", 42))
        n = min(len(X), self.params.get("max_train", 4000))
        sample = X[rng.choice(len(X), n, replace=False)]
        self._std = StandardScaler().fit(sample)
        self.model = OneClassSVM(kernel="rbf", nu=self.params.get("nu", 0.02), gamma="scale")
        self.model.fit(self._std.transform(sample))

    def _score(self, X: np.ndarray) -> np.ndarray:
        return -self.model.decision_function(self._std.transform(X))


class AutoencoderStrategy(AnomalyDetectionStrategy):
    """PyTorch dense autoencoder trained on *normal* rows only; reconstruction MSE
    is the anomaly score. Implementation lives in ml_engine.models.autoencoder."""
    name, algorithm = "autoencoder", "dense_autoencoder"

    def _fit(self, X: np.ndarray) -> None:
        from ml_engine.models.autoencoder import train_autoencoder

        self.net, self.history = train_autoencoder(X, **{k: v for k, v in self.params.items() if k != "normal_only"})

    def _score(self, X: np.ndarray) -> np.ndarray:
        from ml_engine.models.autoencoder import reconstruction_error

        return reconstruction_error(self.net, X)


STRATEGIES: dict[str, type[AnomalyDetectionStrategy]] = {
    s.name: s for s in (ZScoreStrategy, IsolationForestStrategy, OneClassSVMStrategy, AutoencoderStrategy)}


def create_strategy(name: str, **params: Any) -> AnomalyDetectionStrategy:
    try:
        return STRATEGIES[name](**params)
    except KeyError as exc:
        raise ValueError(f"unknown strategy {name}") from exc
