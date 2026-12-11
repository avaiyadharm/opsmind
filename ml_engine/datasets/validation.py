from __future__ import annotations

import numpy as np
import pandas as pd

from ml_engine.datasets.base import SeriesDataset


def series(source: str, entity: str, frame: pd.DataFrame, labels: pd.Series, protocol: str, license_url: str,
           train_rows: int | None = None) -> SeriesDataset:
    if frame.empty or not len(frame.columns) or len(frame) != len(labels):
        raise ValueError("Expected one label for every observation and at least one feature")
    if frame.index.hasnans or frame.index.has_duplicates or not frame.index.is_monotonic_increasing:
        raise ValueError("Observation indices must be present, unique and increasing")
    labels = pd.to_numeric(labels, errors="raise")
    if not labels.isin([0, 1]).all():
        raise ValueError("Expected binary anomaly labels")
    if train_rows is None:
        train_end, validation_end = int(0.6 * len(frame)), int(0.8 * len(frame))
    else:
        train_end, validation_end = int(0.8 * train_rows), train_rows
    if not 1 < train_end < validation_end < len(frame):
        raise ValueError("Too few observations for chronological training, validation and test partitions")
    values = frame.apply(pd.to_numeric, errors="raise").replace([np.inf, -np.inf], np.nan)
    if values.iloc[:train_end].isna().all().any():
        raise ValueError("At least one feature is entirely missing during training")
    return SeriesDataset(source, entity, values, pd.Series(labels.to_numpy(dtype=int), index=frame.index),
                         train_end, validation_end, protocol, license_url)
