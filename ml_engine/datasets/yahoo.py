from pathlib import Path

import pandas as pd

from ml_engine.datasets.base import SeriesDataset
from ml_engine.datasets.validation import series


def load(root: Path, entity: str) -> SeriesDataset:
    frame = pd.read_csv(root / entity)
    name = "is_anomaly" if "is_anomaly" in frame else "anomaly"
    time = "timestamp" if "timestamp" in frame else "timestamps"
    values = frame[["value"]].copy()
    # Yahoo variants include ordinal clocks. Preserve their order without inventing UTC seconds.
    values.index = pd.Index(pd.to_numeric(frame[time], errors="raise"))
    return series("yahoo", entity, values, frame[name], "Single series, 60/20/20; native ordered numeric clock",
                  "https://webscope.sandbox.yahoo.com/catalog.php?datatype=s&did=70")
