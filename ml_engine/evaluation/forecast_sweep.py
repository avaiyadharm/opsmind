"""Rolling-origin comparison of lightweight CPU and memory forecasters."""

from __future__ import annotations

import json
import time
from collections.abc import Callable

import numpy as np

from ml_engine.forecasting import mae_rmse, moving_average, persistence, windows
from ml_engine.synthetic import GeneratorConfig, TelemetryGenerator, default_profiles


def ewma(X: np.ndarray, horizon: int) -> np.ndarray:
    weights = 0.75 ** np.arange(X.shape[1] - 1, -1, -1)
    return np.repeat(np.average(X, axis=1, weights=weights)[:, None], horizon, axis=1)


def damped(X: np.ndarray, horizon: int) -> np.ndarray:
    x = np.arange(X.shape[1], dtype=float)
    x -= x.mean()
    slope = (X @ x) / (x @ x)
    steps = np.cumsum(0.8 ** np.arange(horizon))
    return np.clip(X[:, -1:] + slope[:, None] * steps, 0, 100)


MODELS: dict[str, Callable[[np.ndarray, int], np.ndarray]] = {
    "persistence": persistence, "moving_average": moving_average, "ewma": ewma, "damped": damped,
}


def compare(series: np.ndarray, horizon: int, lookback: int = 36) -> dict:
    first, second = int(len(series) * 0.6), int(len(series) * 0.8)
    val_x, val_y = windows(series[:second], lookback, horizon)
    val_start = first - lookback
    val_x, val_y = val_x[val_start:], val_y[val_start:]
    test_x, test_y = windows(series[second - lookback:], lookback, horizon)
    one_step_train_mae = float(np.abs(np.diff(series[:first])).mean())
    validation_errors = {name: val_y - model(val_x, horizon) for name, model in MODELS.items()}
    selected = min(validation_errors, key=lambda name: float(np.abs(validation_errors[name]).mean()))
    results = {}
    for name, model in MODELS.items():
        start = time.perf_counter()
        prediction = model(test_x, horizon)
        milliseconds = (time.perf_counter() - start) * 1000 / len(test_x)
        error = test_y - prediction
        half_width = np.quantile(np.abs(validation_errors[name]), 0.9, axis=0, method="higher")
        metrics = mae_rmse(test_y, prediction)
        results[name] = {**metrics, "prediction_minus_observation_bias": round(float(-error.mean()), 4),
                         "mase": round(float(np.abs(error).mean()) / one_step_train_mae, 4) if one_step_train_mae else None,
                         "prediction_ms_per_origin": round(milliseconds, 6),
                         "empirical_interval_coverage": round(float((np.abs(error) <= half_width).mean()), 4)}
    return {"horizon_samples": horizon, "validation_origins": len(val_x), "test_origins": len(test_x),
            "selected_on_validation_mae": selected, "test": results}


if __name__ == "__main__":
    runs = []
    for seed in (42, 101, 202):
        frame = TelemetryGenerator(GeneratorConfig(steps=8000, seed=seed)).generate(default_profiles(1))
        for metric in ("cpu_usage", "memory_usage"):
            for horizon in (1, 6, 12):
                runs.append({"seed": seed, "metric": metric, **compare(frame[metric].to_numpy(), horizon)})
    print(json.dumps({"source": "synthetic:opsmind-generator-v1", "interval_seconds": 5,
                      "split": "60/20/20, historical context may cross boundaries but targets cannot",
                      "interval_method": "validation residual quantile by horizon, empirical test coverage", "runs": runs}, indent=2))
