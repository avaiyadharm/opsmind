import numpy as np
import pytest

from ml_engine.anomaly_detection import AnomalyDetectionStrategy, create_strategy
from ml_engine.evaluation.metrics import evaluate, segments
from ml_engine.features.engineering import FEATURES, build_features, temporal_split
from ml_engine.online import OnlineAnomalyDetector
from ml_engine.preprocessing.clean import clean
from ml_engine.registry import ModelRegistry
from ml_engine.synthetic import GeneratorConfig, ScenarioEvent, TelemetryGenerator, default_profiles


@pytest.fixture(scope="module")
def data():
    gen = TelemetryGenerator(GeneratorConfig(steps=3000, seed=7))
    df = gen.generate(default_profiles(2))
    return build_features(clean(df))


def test_generator_is_reproducible_and_labelled():
    a = TelemetryGenerator(GeneratorConfig(steps=500, seed=1)).generate(default_profiles(1))
    b = TelemetryGenerator(GeneratorConfig(steps=500, seed=1)).generate(default_profiles(1))
    assert a.equals(b)
    g = TelemetryGenerator(GeneratorConfig(steps=400, seed=3))
    df = g.generate(default_profiles(1), events={"web-01": [ScenarioEvent("cpu_spike", 100, 20),
                                                            ScenarioEvent("missing_heartbeat", 200, 10)]})
    assert df.is_anomaly.sum() == 20 and len(df) == 390 and df.cpu_usage[100:120].min() >= 88


def test_cleaning_dedupes_orders_and_flags_missing():
    import pandas as pd

    raw = pd.DataFrame({"timestamp": ["2026-01-01T00:00:10Z", "2026-01-01T00:00:00Z", "2026-01-01T00:00:00Z"],
                        "server": "s", "cpu_usage": [50, 150, 150], "memory_usage": [1, 2, 2]})
    out = clean(raw)
    assert len(out) == 2 and out.timestamp.is_monotonic_increasing
    assert out.missing.iloc[0] == 1  # cpu 150 invalid -> NaN -> flagged


def test_features_have_no_lookahead(data):
    from ml_engine.preprocessing.clean import RAW_COLUMNS

    raw = data[data.server == data.server.iloc[0]][["timestamp", "server", "missing", "gap_seconds"] + RAW_COLUMNS].reset_index(drop=True)
    full = build_features(raw)
    head = build_features(raw.iloc[:200])
    np.testing.assert_allclose(full[FEATURES].iloc[:200].to_numpy(), head[FEATURES].to_numpy())  # future rows don't change past features


def test_temporal_split_order(data):
    tr, va, te = temporal_split(data)
    for s in data.server.unique():
        assert tr[tr.server == s].timestamp.max() < va[va.server == s].timestamp.min() < te[te.server == s].timestamp.min()


@pytest.mark.parametrize("name", ["zscore", "isolation_forest", "one_class_svm"])
def test_strategies_detect_better_than_chance(data, name):
    tr, va, te = temporal_split(data)
    m = create_strategy(name, seed=1)
    m.fit(tr[FEATURES].to_numpy())
    m.calibrate(va[FEATURES].to_numpy(), va.is_anomaly.to_numpy())
    scores = m.score(te[FEATURES].to_numpy())
    res = evaluate(te.is_anomaly.to_numpy(), (scores >= m.threshold).astype(int), scores, te.server.to_numpy())
    base_rate = te.is_anomaly.mean()
    assert res["pr_auc"] > 2 * base_rate  # measurably better than random ranking
    explained = m.explain(te[FEATURES].to_numpy()[np.argmax(scores)])
    assert explained and "metric" in explained[0]


def test_autoencoder_trains(data):
    pytest.importorskip("torch")
    tr, va, _ = temporal_split(data)
    m = create_strategy("autoencoder", epochs=3)
    m.fit(tr[tr.is_anomaly == 0][FEATURES].to_numpy())
    assert len(m.history) >= 1 and np.isfinite(m.score(va[FEATURES].to_numpy()[:5])).all()


def test_segments_and_event_metrics():
    assert segments(np.array([0, 1, 1, 0, 1])) == [(1, 3), (4, 5)]
    r = evaluate(np.array([0, 1, 1, 0, 1, 1]), np.array([0, 0, 1, 0, 0, 0]), np.arange(6.0))
    assert r["event_recall"] == 0.5 and r["mean_detection_latency_s"] == 5.0


def test_registry_activate_rollback_and_trusted_load(tmp_path, data):
    reg = ModelRegistry(tmp_path)
    tr, va, _ = temporal_split(data)
    entries = []
    for _ in range(2):
        m = create_strategy("zscore").fit(tr[FEATURES].to_numpy())
        m.calibrate(va[FEATURES].to_numpy(), va.is_anomaly.to_numpy())
        entries.append(reg.register(m, {"f1": 0.1}, {}, activate=True))
    assert reg.active("zscore").model_version == entries[1].model_version
    reg.activate("zscore", entries[0].model_version)  # rollback
    assert reg.active("zscore").model_version == entries[0].model_version
    assert isinstance(reg.load(reg.active("zscore")), AnomalyDetectionStrategy)
    outside = tmp_path.parent / "evil.joblib"
    with pytest.raises(PermissionError):
        AnomalyDetectionStrategy.load(outside, tmp_path)


def test_online_detector_flags_spike_and_debounces(tmp_path):
    det = OnlineAnomalyDetector.untrained_baseline(min_consecutive=2)
    import pandas as pd

    t0 = pd.Timestamp("2026-01-01T00:00:00Z")
    rng = np.random.default_rng(0)
    res = None
    for i in range(70):
        res = det.observe("s1", {"timestamp": t0 + pd.Timedelta(seconds=5 * i), "cpu_usage": 20 + rng.normal(0, 1),
                                 "memory_usage": 40.0, "disk_usage": 50.0, "network_sent_rate": 1e5,
                                 "network_recv_rate": 1e5, "load_avg_1": 1.0, "process_count": 300})
    assert res is not None and not res.is_anomaly
    r1 = det.observe("s1", {"timestamp": t0 + pd.Timedelta(seconds=355), "cpu_usage": 99.0, "memory_usage": 40.0})
    r2 = det.observe("s1", {"timestamp": t0 + pd.Timedelta(seconds=360), "cpu_usage": 99.0, "memory_usage": 40.0})
    assert r1.is_anomaly and not r1.confirmed and r2.confirmed
    assert r1.contributors[0]["metric"] == "cpu"


def test_forecasting_baselines_and_lstm(tmp_path):
    from ml_engine.forecasting import LSTMForecaster, mae_rmse, moving_average, persistence, windows
    from ml_engine.forecasting import run as run_fc

    series = np.linspace(20.0, 40.0, 120)
    X, Y = windows(series, lookback=12, horizon=4)
    assert X.shape == (105, 12) and Y.shape == (105, 4)
    p = persistence(X, 4)
    ma = moving_average(X, 4, k=6)
    assert mae_rmse(Y, p)["mae"] < mae_rmse(Y, ma)["mae"]
    pytest.importorskip("torch")
    fc = LSTMForecaster(lookback=12, horizon=4, hidden=8, seed=1)
    hist = fc.fit(X[:70], Y[:70], X[70:], Y[70:], epochs=2, batch=32)
    assert len(hist) == 2 and fc.predict(X[-3:]).shape == (3, 4)
    res = run_fc(steps=600, lookback=12, horizon=4, report_dir=str(tmp_path))
    assert (tmp_path / "forecast_evaluation.json").exists() and "verdict" in res


def test_host_baselining_mechanics():
    """Stub strategy: score == cpu_usage, global threshold 50. A host whose normal CPU is 10–60 %
    gets its own threshold ≈ its 99.5th percentile; big spikes still fire; incidents after
    calibration don't move the baseline; other hosts keep the global threshold."""
    import pandas as pd

    from ml_engine.anomaly_detection import AnomalyDetectionStrategy

    class CpuScore(AnomalyDetectionStrategy):
        name, algorithm = "stub", "stub"

        def _fit(self, X):
            pass

        def _score(self, X):
            return X[:, 0]

        def _prep(self, X, fit=False):
            return X

        def explain(self, x, top_k=3):
            return [{"metric": "cpu", "deviation": 9.9}]

    strat = CpuScore()
    strat.threshold = 50.0
    det = OnlineAnomalyDetector(strat, "stub", min_consecutive=1, calibration_samples=200, recalibrate_every=20)
    t0 = pd.Timestamp("2026-01-01T00:00:00Z")
    rng = np.random.default_rng(3)

    def feed(i, cpu, host="noisy"):
        return det.observe(host, {"timestamp": t0 + pd.Timedelta(seconds=5 * i), "cpu_usage": cpu, "memory_usage": 40.0,
                                  "disk_usage": 50.0, "network_sent_rate": 1e5, "network_recv_rate": 1e5,
                                  "load_avg_1": 1.0, "process_count": 300})

    early = sum(bool(r and r.is_anomaly) for i in range(212) if (r := feed(i, rng.uniform(10, 60))))
    thr = det.host_threshold("noisy")
    assert 58 < thr <= 60 and early > 20  # ~20 % of samples exceeded the fleet threshold before calibration
    late = sum(bool(r and r.is_anomaly) for i in range(212, 612) if (r := feed(i, rng.uniform(10, 60))))
    assert late <= 6  # ≈0.5 % of 400 samples once the host has its own baseline
    for i in range(612, 700):  # a long incident must not raise the bar
        assert feed(i, 95.0).is_anomaly
    assert det.host_threshold("noisy") == pytest.approx(thr, abs=1.0)
    assert det.host_threshold("other") == 50.0


def test_registry_model_with_stale_feature_set_is_refused(tmp_path, data):
    tr, va, _ = temporal_split(data)
    m = create_strategy("zscore").fit(tr[FEATURES].to_numpy())
    m.calibrate(va[FEATURES].to_numpy(), va.is_anomaly.to_numpy())
    m.features = FEATURES[:-1]  # simulate an artifact trained before a feature was added
    ModelRegistry(tmp_path).register(m, {}, {}, activate=True)
    det = OnlineAnomalyDetector.from_registry(tmp_path, "zscore")
    assert det.model_label == "zscore:untrained-baseline"
