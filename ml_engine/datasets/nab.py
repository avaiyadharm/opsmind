import json
from pathlib import Path

import pandas as pd

from ml_engine.datasets.base import SeriesDataset
from ml_engine.datasets.validation import series


def load(root: Path, entity: str) -> SeriesDataset:
    frame = pd.read_csv(root / "data" / entity, usecols=["timestamp", "value"])
    frame.index = pd.to_datetime(frame.pop("timestamp"), utc=True, errors="raise")
    windows = json.loads((root / "labels/combined_windows.json").read_text())
    if entity not in windows:
        raise ValueError(f"No label entry for {entity}")
    labels = pd.Series(0, index=frame.index)
    for start, end in windows[entity]:
        lo, hi = pd.to_datetime([start, end], utc=True)
        if lo > hi:
            raise ValueError("Reversed NAB anomaly window")
        labels.loc[(frame.index >= lo) & (frame.index <= hi)] = 1
    return series("nab", entity, frame, labels, "Chronological 60/20/20, inclusive anomaly windows; unofficial point/event metrics",
                  "https://github.com/numenta/NAB/blob/master/LICENSE.txt")
