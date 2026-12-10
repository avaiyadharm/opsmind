"""Guards against train/serve skew: the NumPy online path must equal the pandas pipeline."""

import numpy as np
import pandas as pd
import pytest

from ml_engine.features.engineering import FEATURES, build_features
from ml_engine.features.online_features import latest_features
from ml_engine.preprocessing.clean import RAW_COLUMNS, clean


@pytest.mark.parametrize("seed", range(6))
@pytest.mark.parametrize("n", [1, 2, 5, 13, 40, 75])
def test_matches_pandas_pipeline(seed, n):
    rng = np.random.default_rng(seed)
    t0 = pd.Timestamp("2026-01-01T00:00:00Z")
    steps = np.cumsum(rng.choice([5, 5, 5, 5, 0, 12, 60], size=n))  # includes duplicates and gaps
    rows = []
    for i, s in enumerate(steps):
        r = {"timestamp": t0 + pd.Timedelta(seconds=int(s)), "cpu_usage": rng.uniform(-5, 110), "memory_usage": rng.uniform(0, 100),
             "disk_usage": rng.uniform(40, 60), "network_sent_rate": rng.lognormal(10, 1), "network_recv_rate": rng.lognormal(11, 1),
             "load_avg_1": rng.uniform(-0.5, 8), "process_count": rng.integers(200, 400)}
        for c in RAW_COLUMNS:
            if rng.random() < 0.1:
                r[c] = None
        rows.append(r)
    rng.shuffle(rows)  # out-of-order arrival
    df = pd.DataFrame(rows).assign(server="s")
    expected = build_features(clean(df))[FEATURES].to_numpy()[-1]
    np.testing.assert_allclose(latest_features(rows), expected, rtol=1e-9, atol=1e-9)
