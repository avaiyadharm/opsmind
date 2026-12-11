import json

import numpy as np
import pandas as pd
import pytest

from ml_engine.datasets.registry import load
from ml_engine.evaluation.public_series import benchmark


def test_nab_window_alignment_and_held_out_threshold(tmp_path):
    (tmp_path / "labels").mkdir()
    (tmp_path / "data").mkdir()
    ts = pd.date_range("2026-01-01", periods=100, freq="7min", tz="UTC")
    path = tmp_path / "data/x.csv"
    frame = pd.DataFrame({"timestamp": ts, "value": np.sin(np.arange(100))})
    frame.to_csv(path, index=False)
    (tmp_path / "labels/combined_windows.json").write_text(json.dumps({"x.csv": [[str(ts[87]), str(ts[91])]]}))
    data = load("nab", tmp_path, "x.csv")
    assert data.labels.sum() == 5
    report = benchmark(data)
    frame.loc[80:, "value"] = 8000.0
    frame.to_csv(path, index=False)
    altered = benchmark(load("nab", tmp_path, "x.csv"))
    assert altered["threshold"] == report["threshold"]
    assert report["rows"] == [60, 20, 20]
    assert report["results"]["delay_unit"] == "seconds"
    assert altered["normalized_sha256"] != report["normalized_sha256"]


def test_smd_preserves_published_test_and_native_clock(tmp_path):
    for folder, arr in (("train", np.ones((30, 2))), ("test", np.ones((20, 2))), ("test_label", np.zeros(20))):
        (tmp_path / folder).mkdir()
        np.savetxt(tmp_path / folder / "machine.txt", arr, delimiter=",")
    data = load("smd", tmp_path, "machine.txt")
    assert (data.train_end, data.validation_end) == (24, 30)
    assert benchmark(data)["results"]["delay_unit"] == "samples"


def test_yahoo_excludes_label_and_rejects_repeated_clock(tmp_path):
    path = tmp_path / "a.csv"
    frame = pd.DataFrame({"timestamp": range(20), "value": range(20), "is_anomaly": [0]*19+[1]})
    frame.to_csv(path, index=False)
    assert list(load("yahoo", tmp_path, path.name).values.columns) == ["value"]
    frame.loc[1, "timestamp"] = 0
    frame.to_csv(path, index=False)
    with pytest.raises(ValueError, match="unique"):
        load("yahoo", tmp_path, path.name)


def test_skab_excludes_both_label_columns_and_rejects_unknown_label(tmp_path):
    frame = pd.DataFrame({"datetime": pd.date_range("2026", periods=30, freq="s"), "sensor": range(30),
                          "anomaly": 0, "changepoint": 1})
    path = tmp_path / "pump.csv"
    frame.to_csv(path, index=False, sep=";")
    assert list(load("skab", tmp_path, path.name).values.columns) == ["sensor"]
    frame.loc[15, "anomaly"] = np.nan
    frame.to_csv(path, index=False, sep=";")
    with pytest.raises(ValueError, match="binary"):
        load("skab", tmp_path, path.name)


def test_review_annotation_timezone_and_idempotence(tmp_path):
    from ml_engine.datasets.annotations import read, record

    path = tmp_path / "labels.sqlite3"
    for start in ("2026-08-01T12:00:00+05:30", "2026-08-01T06:30:00Z"):
        record(path, "host-a", start, "2026-08-01T06:40:00Z", "expected_workload")
    assert len(read(path, "host-a")) == 1
    assert read(path, "host-b") == []
    with pytest.raises(ValueError, match="time zone"):
        record(path, "host-a", "2026-08-01T06:30:00", "2026-08-01T06:40:00Z", "normal")


def test_causal_features_unchanged_by_future_samples():
    from ml_engine.evaluation.public_series import causal_features

    values = pd.DataFrame({"cpu": [10, 12, 15, 80, 50]})
    expected = causal_features(values.iloc[:3])
    pd.testing.assert_frame_equal(causal_features(values).iloc[:3], expected)
    assert expected.iloc[2]["cpu_delta"] == 3
