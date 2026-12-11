"""Evaluate one native series locally. Example commands in docs/V2_DATASETS.md."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest
from sklearn.impute import SimpleImputer

from ml_engine.datasets.base import SeriesDataset
from ml_engine.datasets.registry import LOADERS, load
from ml_engine.evaluation.metrics import evaluate, segments


def causal_features(values: pd.DataFrame) -> pd.DataFrame:
    """Retain native levels and add per-sample changes and trailing residuals."""
    previous_level = values.ewm(span=12, adjust=False, ignore_na=True).mean().shift(1)
    return pd.concat([
        values,
        values.diff().add_suffix("_delta"),
        (values - previous_level).add_suffix("_residual"),
    ], axis=1)


def benchmark(data: SeriesDataset, seed: int = 42, detector: str = "isolation_forest", temporal: bool = False,
              *, normal_calibration: bool = False) -> dict:
    a, b = data.train_end, data.validation_end
    features = causal_features(data.values) if temporal else data.values
    imputer = SimpleImputer(strategy="median", add_indicator=True)
    train = imputer.fit_transform(features.iloc[:a])
    validation = imputer.transform(features.iloc[a:b])
    test = imputer.transform(features.iloc[b:])
    if detector == "isolation_forest":
        model = IsolationForest(n_estimators=100, max_samples=min(256, len(train)), random_state=seed, n_jobs=1)
        model.fit(train)
        val_scores, scores = -model.score_samples(validation), -model.score_samples(test)
        name = "native-feature Isolation Forest (100 trees)"
    elif detector == "robust_z":
        center = np.median(train, axis=0)
        spread = np.median(np.abs(train - center), axis=0) * 1.4826
        std = np.std(train, axis=0)
        scale = np.where(spread > 1e-9, spread, np.where(std > 1e-9, std, 1.0))
        val_scores = np.max(np.abs((validation - center) / scale), axis=1)
        scores = np.max(np.abs((test - center) / scale), axis=1)
        name = "training median and MAD, maximum standardized deviation"
    else:
        raise ValueError(f"Unknown detector {detector}")
    # Fixed operating point with no test-label tuning.
    calibration_scores = val_scores
    if normal_calibration:
        known_normal = data.labels.iloc[a:b].to_numpy() == 0
        calibration_scores = val_scores[known_normal]
        if len(calibration_scores) < 100:
            raise ValueError("Normal-only calibration requires at least 100 normal validation observations")
    threshold = float(np.quantile(calibration_scores, 0.99))
    pred = scores > threshold
    truth = data.labels.iloc[b:].to_numpy()
    results = evaluate(truth, pred, scores)
    # The general telemetry evaluator assumes a 5s clock. Compute delays in native time instead.
    results.pop("mean_detection_latency_s")
    results.pop("p90_detection_latency_s")
    clock = features.index[b:]
    delays = []
    for start, end in segments(truth):
        hits = np.flatnonzero(pred[start:end])
        if len(hits):
            hit = start + int(hits[0])
            delays.append((clock[hit] - clock[start]).total_seconds() if isinstance(clock, pd.DatetimeIndex) else hit - start)
    unit = "seconds" if isinstance(clock, pd.DatetimeIndex) else "samples"
    results.update(delay_unit=unit, detected_event_delays=delays, missed_events=results["events"] - len(delays))
    fingerprint = hashlib.sha256(pd.util.hash_pandas_object(data.values, index=True).values.tobytes()
                                 + data.labels.to_numpy(dtype="int8").tobytes()).hexdigest()
    return {"dataset": data.source, "entity": data.entity, "protocol": data.protocol, "source": data.license_reference,
            "normalized_sha256": fingerprint, "features": list(features.columns), "rows": [a, b-a, len(test)],
            "seed": seed, "feature_set": "causal_temporal" if temporal else "native", "model": name, "threshold": threshold,
            "calibration": "99th percentile of labelled-normal validation scores" if normal_calibration else "99th percentile of validation scores",
            "calibration_rows": len(calibration_scores), "results": results}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("dataset", choices=LOADERS)
    ap.add_argument("root", type=Path)
    ap.add_argument("entity")
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--detector", choices=["isolation_forest", "robust_z"], default="isolation_forest")
    ap.add_argument("--temporal", action="store_true")
    ap.add_argument("--normal-calibration", action="store_true")
    args = ap.parse_args()
    result = benchmark(load(args.dataset, args.root, args.entity), args.seed, args.detector, args.temporal,
                       normal_calibration=args.normal_calibration)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
