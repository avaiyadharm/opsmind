from pathlib import Path

import numpy as np
import pandas as pd

from ml_engine.datasets.base import SeriesDataset
from ml_engine.datasets.validation import series


def load(root: Path, entity: str) -> SeriesDataset:
    train = pd.read_csv(root / "train" / entity, header=None)
    test = pd.read_csv(root / "test" / entity, header=None)
    labels = pd.read_csv(root / "test_label" / entity, header=None)
    if train.shape[1] != test.shape[1] or labels.shape != (len(test), 1):
        raise ValueError("SMD feature dimensions or test labels disagree")
    frame = pd.concat([train, test], ignore_index=True)
    frame.columns = [f"sensor_{i}" for i in range(train.shape[1])]
    return series("smd", entity, frame, pd.Series(np.r_[np.zeros(len(train)), labels[0]]),
                  "Single machine, published test split; last fifth of presumed-normal train for calibration, sample index",
                  "https://github.com/NetManAIOps/OmniAnomaly", train_rows=len(train))
