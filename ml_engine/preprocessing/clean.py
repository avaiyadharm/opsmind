"""Validation and cleaning of raw telemetry frames."""

from __future__ import annotations

import numpy as np
import pandas as pd

RAW_COLUMNS = ["cpu_usage", "memory_usage", "disk_usage", "network_sent_rate", "network_recv_rate",
               "load_avg_1", "process_count"]
BOUNDED = {"cpu_usage": (0, 100), "memory_usage": (0, 100), "disk_usage": (0, 100)}


def clean(df: pd.DataFrame, interval_seconds: int = 5) -> pd.DataFrame:
    """Dedupe, order, validate ranges, and add missing-data indicators.

    * duplicates on (server, timestamp) are removed (agents may retransmit)
    * rows are sorted by time per server (late batches arrive out of order)
    * out-of-range values are set to NaN (sensor glitches) then forward-filled
      with a limit, so long gaps stay NaN -> visible via ``missing`` indicator
    * ``gap_seconds`` records time since previous sample (heartbeat gaps)
    """
    df = df.copy()
    df["timestamp"] = pd.to_datetime(df["timestamp"], utc=True)
    if "server" not in df:
        df["server"] = "default"
    df = df.drop_duplicates(subset=["server", "timestamp"]).sort_values(["server", "timestamp"])
    for col in RAW_COLUMNS:
        if col not in df:
            df[col] = np.nan
        df[col] = pd.to_numeric(df[col], errors="coerce")
    for col, (lo, hi) in BOUNDED.items():
        df.loc[(df[col] < lo) | (df[col] > hi), col] = np.nan
    for col in ("network_sent_rate", "network_recv_rate", "load_avg_1", "process_count"):
        df.loc[df[col] < 0, col] = np.nan
    df["missing"] = df[RAW_COLUMNS].isna().any(axis=1).astype(float)
    df[RAW_COLUMNS] = df.groupby("server")[RAW_COLUMNS].ffill(limit=3)
    df["gap_seconds"] = df.groupby("server")["timestamp"].diff().dt.total_seconds().fillna(interval_seconds)
    return df.reset_index(drop=True)
