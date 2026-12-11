"""Compare identical regular, irregular and interrupted streams across detector revisions."""

from __future__ import annotations

import json
import statistics
from datetime import UTC, datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

from ml_engine.evaluation.real_telemetry import COLS
from ml_engine.trend import TrendDetector

START = datetime(2026, 1, 1, tzinfo=UTC)


def evaluate() -> dict:
    results = {}
    for case in ("regular", "irregular", "interrupted", "temporary_spike", "flat", "recovery"):
        errors: list[float] = []
        delays: list[float] = []
        positive_runs = 0
        for seed in range(20):
            rng = np.random.default_rng(7000 + seed)
            detector = TrendDetector()
            elapsed = onset = 0.0
            first = None
            for i in range(180):
                elapsed += float(rng.uniform(5, 14)) if case == "irregular" else 5.0
                if i == 80:
                    onset = elapsed
                level = 45.0
                if case in {"regular", "irregular"} and i >= 80:
                    level += 0.045 * (elapsed - onset)
                if case == "interrupted" and i >= 80:
                    # Ten individually flat segments; the increases occur while disconnected.
                    if (i - 80) % 10 == 0:
                        elapsed += 180.0
                    level += 1.8 * (1 + (i - 80) // 10)
                if case == "temporary_spike" and 80 <= i < 83:
                    level += 15
                if case == "recovery" and i >= 80:
                    level -= 0.035 * (elapsed - onset)
                row = {"timestamp": START + timedelta(seconds=elapsed), "memory_usage": level + rng.normal(0, 0.08)}
                signals = detector.observe("host", row)
                if signals and first is None:
                    first = elapsed
                if signals and case in {"regular", "irregular"} and i >= 116:
                    errors.append(abs(signals[0].slope_per_min - 2.7))
            if first is not None:
                positive_runs += 1
                if case in {"regular", "irregular"}:
                    delays.append(first - onset)
        results[case] = {"streams": 20, "streams_with_signal": positive_runs,
                         "mean_delay_seconds": round(statistics.mean(delays), 2) if delays else None,
                         "slope_mae_points_per_min": round(statistics.mean(errors), 4) if errors else None}
    return results


def real_alarms(csv: Path) -> dict:
    frame = pd.read_csv(csv, header=None, names=COLS)
    frame["timestamp"] = pd.to_datetime(frame["timestamp"], utc=True)
    detector = TrendDetector()
    previous = False
    episodes = 0
    for row in frame.to_dict("records"):
        active = bool(detector.observe("host", row))
        episodes += int(active and not previous)
        previous = active
    return {"rows": len(frame), "trend_episodes": episodes, "labels": "unreviewed"}


if __name__ == "__main__":
    result = {"synthetic": evaluate(), "seeds": [7000, 7019], "detector": "trend-only, default parameters"}
    source = Path("data/raw/real_macbook_metrics.csv")
    if source.exists():
        result["existing_telemetry"] = real_alarms(source)
    print(json.dumps(result, indent=2))
