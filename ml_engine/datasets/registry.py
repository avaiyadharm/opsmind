from pathlib import Path

from ml_engine.datasets import nab, skab, smd, yahoo
from ml_engine.datasets.base import SeriesDataset

LOADERS = {"nab": nab.load, "smd": smd.load, "yahoo": yahoo.load, "skab": skab.load}


def load(name: str, root: Path, entity: str) -> SeriesDataset:
    path = Path(entity)
    if path.is_absolute() or ".." in path.parts:
        raise ValueError("Select a series relative to its dataset directory")
    return LOADERS[name](root, entity)
