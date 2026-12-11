from copy import deepcopy

from ml_engine import checkpoint
from ml_engine.online import OnlineAnomalyDetector


def test_restart_mid_alarm_matches_uninterrupted_inference():
    def create():
        det = OnlineAnomalyDetector.untrained_baseline(trend=True)
        det.calibration_samples = det.trend.warmup = 24
        return det

    def row(i):
        return {"timestamp": i * 5, "cpu_usage": 40 + i % 3 if i < 90 else 98,
                "disk_usage": 60, "memory_usage": 40 + max(0, i - 65) * 0.2}

    active, resumed = create(), create()
    for i in range(93):
        active.observe("s", row(i))
    saved = checkpoint.serialize(active, "s")
    assert checkpoint.restore(resumed, "s", saved)
    for i in range(93, 140):
        assert resumed.observe("s", row(i)) == active.observe("s", row(i))
    stale = deepcopy(saved)
    stale["config"]["model"] = "other"
    assert not checkpoint.restore(resumed, "s", stale)
    corrupt = deepcopy(saved)
    corrupt["rows"].reverse()
    assert not checkpoint.restore(resumed, "s", corrupt)
    assert not checkpoint.restore(resumed, "s", {"schema_version": 800})
