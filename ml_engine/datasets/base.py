from __future__ import annotations

from dataclasses import dataclass

import pandas as pd


@dataclass(frozen=True)
class SeriesDataset:
    """One entity in native units. Boundaries are exclusive row offsets."""
    source: str
    entity: str
    values: pd.DataFrame
    labels: pd.Series
    train_end: int
    validation_end: int
    protocol: str
    license_reference: str
