"""Replay *real* telemetry (collected by the OpsMind agent from an authorised machine) through
every trained detector and count alarms.

    python -m ml_engine.evaluation.real_telemetry data/raw/real_macbook_metrics.csv

The data is unlabelled: it was recorded during ordinary development use, so every confirmed,
explained alarm is reported for manual review and counted as an *alarm rate*, not as a
precision/recall figure. This complements the synthetic evaluation, whose "normal" data
turned out too clean to separate detectors by false-alarm rate.
CSV columns: timestamp,cpu,memory,disk,net_sent,net_recv,load,process_count (no header).
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd

from ml_engine.online import OnlineAnomalyDetector
from ml_engine.registry import ModelRegistry

COLS = ["timestamp", "cpu_usage", "memory_usage", "disk_usage", "network_sent_rate", "network_recv_rate", "load_avg_1",
        "process_count"]


def replay(df: pd.DataFrame, det: OnlineAnomalyDetector) -> list[dict]:
    alarms, in_episode = [], False
    for row in df.to_dict("records"):
        r = det.observe("real", {k: (None if pd.isna(v) else v) for k, v in row.items()})
        alarm = bool(r and r.confirmed and r.contributors)
        if r is not None and alarm and not in_episode:
            alarms.append({"t": str(row["timestamp"]), "cpu": row["cpu_usage"], "memory": row["memory_usage"],
                           "contributors": r.contributors, "score": round(r.score, 4)})
        in_episode = alarm
    return alarms


def main(path: str, model_dir: str = "artifacts/models", calibration: int = 360) -> dict:
    df = pd.read_csv(path, header=None, names=COLS)
    df["timestamp"] = pd.to_datetime(df["timestamp"], utc=True)
    gaps = df.timestamp.diff().dt.total_seconds().fillna(0)

    def observed_hours(from_idx: int = 0) -> float:
        # observed time only: intervals > 60 s are outages/sleep, not monitoring time
        g = gaps.iloc[from_idx + 1:]
        return float(g[g <= 60].sum()) / 3600

    hours = observed_hours()
    out = {"source": f"real:{Path(path).name} (OpsMind agent, authorised development machine, unlabelled)",
           "samples": len(df), "hours": round(hours, 2), "wall_clock_hours": round((df.timestamp.max() - df.timestamp.min()).total_seconds() / 3600, 2),
           "outages_over_60s": int((gaps > 60).sum()),
           "cpu": df["cpu_usage"].describe().round(2).to_dict(), "memory": df["memory_usage"].describe().round(2).to_dict(),
           "detectors": {}}
    names = sorted({e.model_name for e in ModelRegistry(model_dir).list()})
    for name in names:
        row: dict = {}
        for cal in (0, calibration):  # without and with per-host baselining
            det = OnlineAnomalyDetector.from_registry(model_dir, name, calibration_samples=cal)
            alarms = replay(df, det)
            post = [a for a in alarms if pd.Timestamp(a["t"]) >= df.timestamp.iloc[min(cal, len(df) - 1)]] if cal else alarms
            post_hours = observed_hours(min(cal, len(df) - 1)) if cal else hours
            row["baseline" if cal else "global"] = {
                "model": det.model_label, "alarms": len(alarms), "alarms_after_warmup": len(post),
                "alarms_per_hour": round(len(post) / post_hours, 2) if post_hours else None, "episodes": alarms}
        out["detectors"][name] = row
    Path("reports").mkdir(exist_ok=True)
    Path("reports/real_telemetry_evaluation.json").write_text(json.dumps(out, indent=2, default=str))
    lines = ["# Detectors on real telemetry (unlabelled)", "", f"Source: {out['source']}  ",
             f"{out['samples']} samples over {out['hours']} h observed ({out['outages_over_60s']} outage(s) > 60 s excluded) · CPU mean {out['cpu']['mean']} % (max {out['cpu']['max']}) · "
             f"memory mean {out['memory']['mean']} %", f"Per-host baselining warm-up: {calibration} samples "
             f"({calibration * 5 / 60:.0f} min); 'with baselining' counts alarms after warm-up only.", "",
             "| Detector | Alarms/h fleet threshold | Alarms/h with per-host baselining | Triggered by (fleet threshold) |",
             "|---|---|---|---|"]
    for n, d in out["detectors"].items():
        g, b = d["global"], d["baseline"]
        trig = sorted({c["metric"] for e in g["episodes"] for c in e["contributors"]})
        lines.append(f"| {n} | {g['alarms_per_hour']} ({g['alarms']}) | {b['alarms_per_hour']} ({b['alarms_after_warmup']}) | "
                     f"{', '.join(trig) or '—'} |")
    lines += ["", "Alarms on real data are not necessarily false: they are listed in the JSON report for manual review."]
    Path("reports/real_telemetry_evaluation.md").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))
    return out


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "data/raw/real_macbook_metrics.csv")
