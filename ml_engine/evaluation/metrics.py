"""Evaluation utilities: point-wise metrics + event-level recall + detection latency."""

from __future__ import annotations

from typing import Any

import numpy as np
from sklearn.metrics import average_precision_score, confusion_matrix, f1_score, precision_score, recall_score


def segments(y: np.ndarray) -> list[tuple[int, int]]:
    """Contiguous runs of 1s as [start, end) index pairs. O(n)."""
    out, start = [], None
    for i, v in enumerate(y):
        if v and start is None:
            start = i
        elif not v and start is not None:
            out.append((start, i))
            start = None
    if start is not None:
        out.append((start, len(y)))
    return out


def evaluate(y: np.ndarray, pred: np.ndarray, scores: np.ndarray, groups: np.ndarray | None = None,
             interval_seconds: int = 5) -> dict[str, Any]:
    tn, fp, fn, tp = confusion_matrix(y, pred, labels=[0, 1]).ravel()
    # event-level: an anomaly segment counts as detected if any point inside is flagged
    detected, latencies, n_events = 0, [], 0
    groups = groups if groups is not None else np.zeros(len(y))
    for g in np.unique(groups):
        m = groups == g
        yg, pg = y[m], pred[m]
        for s, e in segments(yg):
            n_events += 1
            hits = np.flatnonzero(pg[s:e])
            if len(hits):
                detected += 1
                latencies.append(int(hits[0]) * interval_seconds)
    return {
        "precision": round(float(precision_score(y, pred, zero_division=0)), 4),
        "recall": round(float(recall_score(y, pred, zero_division=0)), 4),
        "f1": round(float(f1_score(y, pred, zero_division=0)), 4),
        "accuracy": round(float((tp + tn) / len(y)), 4),
        "false_positive_rate": round(float(fp / max(fp + tn, 1)), 4),
        "pr_auc": round(float(average_precision_score(y, scores)), 4) if y.sum() else None,
        "confusion_matrix": {"tn": int(tn), "fp": int(fp), "fn": int(fn), "tp": int(tp)},
        "event_recall": round(detected / n_events, 4) if n_events else None,
        "events": n_events,
        "events_detected": detected,
        "mean_detection_latency_s": round(float(np.mean(latencies)), 1) if latencies else None,
        "p90_detection_latency_s": round(float(np.percentile(latencies, 90)), 1) if latencies else None,
    }
