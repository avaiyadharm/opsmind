from pathlib import Path

import pandas as pd

from ml_engine.datasets.base import SeriesDataset
from ml_engine.datasets.validation import series


def load(root: Path, entity: str) -> SeriesDataset:
    frame = pd.read_csv(root / entity, sep=";")
    frame.index = pd.to_datetime(frame.pop("datetime"), utc=True, errors="raise")
    labels = frame.pop("anomaly")
    frame = frame.drop(columns=["changepoint"])
    return series("skab", entity, frame, labels, "Single experiment, 60/20/20; anomaly labels, change-point column excluded",
                  "https://github.com/waico/SKAB#license")
