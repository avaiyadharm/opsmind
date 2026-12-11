"""Online (streaming) anomaly detection used by the backend workers.

Per server we keep a bounded RingBuffer of recent raw rows (O(window) memory per
server). For each new observation the *same* offline feature function computes the
features for the latest row, so training and serving cannot diverge.

To avoid alert storms a detection is only *confirmed* after ``min_consecutive``
anomalous samples in a row (debouncing).
"""

from __future__ import annotations

import logging
import threading
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np

from ml_engine.anomaly_detection import AnomalyDetectionStrategy, ZScoreStrategy
from ml_engine.features.engineering import FEATURES, LONG, SHORT
from ml_engine.features.online_features import latest_features, timestamp_seconds
from ml_engine.features.windows import RingBuffer
from ml_engine.registry import ModelRegistry
from ml_engine.trend import TrendDetector

log = logging.getLogger("opsmind.ml")


@dataclass
class AnomalyResult:
    server_id: str
    timestamp: datetime
    score: float
    threshold: float
    is_anomaly: bool
    confirmed: bool
    contributors: list[dict[str, Any]] = field(default_factory=list)
    model: str = ""


class OnlineAnomalyDetector:
    """Per-host baselining: models are trained on a fleet, but "normal" differs per machine
    (measured on real telemetry: reports/real_telemetry_evaluation.md). After
    ``calibration_samples`` scored samples, a server's threshold becomes
    max(global threshold, ``host_quantile`` of that server's own scores), refreshed every
    ``recalibrate_every`` samples. During warm-up every score is learned (the standard
    assumption that warm-up is mostly normal; bursty-but-healthy hosts raise their own bar).
    After calibration, each run of flagged samples is held back until it ends: short runs
    (< ``sustained``) are learned, sustained runs are discarded whole, so a long incident
    cannot teach the detector that it is normal. Isolated flags must be kept: excluding every
    flagged sample truncates the distribution and makes each recalibration drift the
    threshold downwards (both failure modes are covered by the unit test).
    0 disables it."""

    def __init__(self, strategy: AnomalyDetectionStrategy, model_label: str, min_consecutive: int = 2,
                 history: int = LONG + SHORT, calibration_samples: int = 360, host_quantile: float = 0.995,
                 recalibrate_every: int = 60, sustained: int = 6, trend: TrendDetector | None = None) -> None:
        model = getattr(strategy, "model", None)
        if model is not None and hasattr(model, "n_jobs"):
            model.n_jobs = 1  # single-row scoring: a thread pool per call costs more than it saves
        self.strategy = strategy
        self.model_label = model_label
        self.min_consecutive = min_consecutive
        self.history = history
        self._buffers: dict[str, RingBuffer[dict]] = {}
        self._streak: dict[str, int] = {}
        self._locks = [threading.Lock() for _ in range(32)]
        self._latest: dict[str, float] = {}
        self.calibration_samples, self.host_quantile, self.recalibrate_every = calibration_samples, host_quantile, recalibrate_every
        self.sustained = sustained
        self._pending: dict[str, list[float]] = {}
        self._scores: dict[str, RingBuffer[float]] = {}
        self._seen: dict[str, int] = {}
        self._host_thr: dict[str, float] = {}
        # slow-leak detector running alongside the point-anomaly model (None disables it)
        self.trend = trend
    def reset_host(self, server_id: str) -> None:
        """An aborted analysis transaction must not advance the live model."""
        with self._locks[hash(server_id) % len(self._locks)]:
            for mapping in (self._buffers, self._latest, self._streak, self._scores,
                            self._seen, self._host_thr, self._pending):
                mapping.pop(server_id, None)
            if self.trend is not None:
                self.trend.reset_host(server_id)

    def host_threshold(self, server_id: str) -> float:
        return self._host_thr.get(server_id, float(self.strategy.threshold or 0.0))

    def _update_baseline(self, server_id: str, score: float, flagged: bool) -> None:
        if self.calibration_samples <= 0:
            return
        buf = self._scores.setdefault(server_id, RingBuffer(max(self.calibration_samples * 4, 1)))
        pending = self._pending.setdefault(server_id, [])
        if server_id not in self._host_thr:  # warm-up: learn everything
            buf.append(score)
        elif flagged:
            if len(pending) < self.sustained:
                pending.append(score)  # a full list already marks the entire run for discard
        else:
            if len(pending) < self.sustained:
                for p in pending:
                    buf.append(p)
            pending.clear()
            buf.append(score)
        n = self._seen[server_id] = self._seen.get(server_id, 0) + 1
        if len(buf) >= self.calibration_samples and (server_id not in self._host_thr or n % self.recalibrate_every == 0):
            q = float(np.quantile(buf.to_list(), self.host_quantile))
            self._host_thr[server_id] = max(float(self.strategy.threshold or 0.0), q)

    @classmethod
    def from_registry(cls, model_dir: str | Path, name: str, min_consecutive: int = 2,
                      calibration_samples: int = 360, trend: bool = True) -> OnlineAnomalyDetector:
        reg = ModelRegistry(model_dir)
        entry = reg.active(name)
        if entry is not None:
            try:
                strategy = reg.load(entry)
                if list(strategy.features) != list(FEATURES):
                    # trained with an older feature set: scoring would be wrong (or crash on shape)
                    log.warning("model %s:%s was trained on a different feature set; retrain it "
                                "(python -m ml_engine.training.train). Using the z-score baseline.",
                                entry.model_name, entry.model_version)
                else:
                    return cls(strategy, f"{entry.model_name}:{entry.model_version}", min_consecutive,
                               calibration_samples=calibration_samples,
                               trend=TrendDetector(warmup=calibration_samples) if trend else None)
            except Exception as exc:  # e.g. torch missing for autoencoder -> degrade to baseline
                log.warning("could not load model %s: %s; using the z-score baseline", name, exc)
        return cls.untrained_baseline(min_consecutive, trend=trend)

    @classmethod
    def untrained_baseline(cls, min_consecutive: int = 2, trend: bool = False) -> OnlineAnomalyDetector:
        """No trained artifact: a robust-z baseline with neutral scaling. Clearly labelled."""
        z = ZScoreStrategy(threshold=4.0)
        z.scaler.fit(np.vstack([np.zeros(len(FEATURES)), np.ones(len(FEATURES))]))
        z.scaler.center_, z.scaler.scale_ = np.zeros(len(FEATURES)), np.ones(len(FEATURES))
        # only z-score style features are meaningful without fitted scaling
        z.CORE = ["cpu_z", "mem_z", "disk_z", "net_recv_z", "net_sent_z"]
        z._fit(np.zeros((1, len(FEATURES))))
        z.threshold, z.fitted = 4.0, True
        return cls(z, "zscore:untrained-baseline", min_consecutive, trend=TrendDetector() if trend else None)

    def observe(self, server_id: str, row: dict[str, Any]) -> AnomalyResult | None:
        """Advance once per increasing timestamp. Late rows remain available in storage."""
        with self._locks[hash(server_id) % len(self._locks)]:
            t = timestamp_seconds(row["timestamp"])
            if not np.isfinite(t) or t <= self._latest.get(server_id, float("-inf")):
                return None
            self._latest[server_id] = t
            return self._observe_ordered(server_id, row, t)

    def _observe_ordered(self, server_id: str, row: dict[str, Any], epoch: float) -> AnomalyResult | None:
        buf = self._buffers.setdefault(server_id, RingBuffer(self.history))
        buf.append(row)
        rows = buf.to_list()
        if len(rows) < SHORT:
            return None
        x = latest_features(rows)  # NumPy fast path, verified equal to build_features(clean(df))
        ts = datetime.fromtimestamp(epoch, UTC)
        score = float(self.strategy.score(x.reshape(1, -1))[0])
        thr = self.host_threshold(server_id)
        model_anom = score >= thr
        trends = self.trend.observe(server_id, rows[-1]) if self.trend is not None else []
        is_anom = model_anom or bool(trends)
        self._streak[server_id] = self._streak.get(server_id, 0) + 1 if is_anom else 0
        confirmed = self._streak[server_id] >= self.min_consecutive
        self._update_baseline(server_id, score, model_anom)
        contributors = self.strategy.explain(x) if model_anom else []
        for t in trends:  # deviation normalised so the firing floor maps to 3 (the reporting cut-off)
            floor = self.trend.floor(server_id, t.metric) if self.trend is not None else 1.0
            dev = round(3 * t.rise / max(floor, 1e-9), 2)
            c: dict[str, Any] = {"metric": t.metric, "deviation": dev, "detector": "trend",
                                 "rise_pct_points": t.rise, "slope_per_min": t.slope_per_min, "r2": t.r2,
                                 "elapsed_seconds": t.elapsed_seconds, "max_interval_seconds": t.max_interval_seconds,
                                 "observations": t.observations}
            same = [k for k in contributors if k["metric"] == t.metric]
            if not same or max(float(k.get("deviation") or 0) for k in same) < dev:
                contributors = [k for k in contributors if k["metric"] != t.metric] + [c]  # one entry per metric
        contributors.sort(key=lambda c: -(c.get("deviation") or 0))
        return AnomalyResult(server_id, ts, score, thr, is_anom, confirmed, contributors,
                             self.model_label + ("+trend" if trends else ""))
