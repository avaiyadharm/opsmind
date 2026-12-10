"""Train, calibrate and evaluate all anomaly detectors on reproducible data.

    python -m ml_engine.training.train [--steps 8000 --servers 4 --seed 42] [--real data/raw/x.csv]

Pipeline: generate/load -> clean -> features -> temporal split (60/20/20 per server)
-> fit on train -> threshold on validation (max F1) -> evaluate on held-out test
-> register artifacts + write reports/ml_evaluation.{json,md}.

All numbers in the report are measured by this script on this machine.
"""

from __future__ import annotations

import argparse
import json
import platform
import time
from pathlib import Path

import numpy as np
import pandas as pd

from ml_engine.anomaly_detection import create_strategy
from ml_engine.evaluation.metrics import evaluate
from ml_engine.features.engineering import FEATURES, build_features, temporal_split
from ml_engine.preprocessing.clean import clean
from ml_engine.registry import ModelRegistry
from ml_engine.synthetic import SOURCE, GeneratorConfig, TelemetryGenerator, default_profiles


def torch_available() -> bool:
    try:
        import torch  # noqa: F401
        return True
    except Exception:
        return False


def load_data(args) -> tuple[pd.DataFrame, str]:
    if args.data:
        return pd.read_csv(args.data), f"file:{args.data}"
    gen = TelemetryGenerator(GeneratorConfig(steps=args.steps, seed=args.seed))
    return gen.generate(default_profiles(args.servers)), SOURCE


def run(args) -> dict:
    raw, source = load_data(args)
    df = build_features(clean(raw))
    train, val, test = temporal_split(df)
    Xtr, Xva, Xte = (d[FEATURES].to_numpy() for d in (train, val, test))
    yva, yte = val["is_anomaly"].to_numpy(), test["is_anomaly"].to_numpy()
    groups = test["server"].to_numpy()
    normal_tr = Xtr[train["is_anomaly"].to_numpy() == 0]

    candidates = ["zscore", "isolation_forest", "one_class_svm"] + (["autoencoder"] if torch_available() else [])
    registry = ModelRegistry(args.model_dir)
    results, entries = {}, {}
    for name in candidates:
        params = {"seed": args.seed}
        model = create_strategy(name, **params)
        # IF/zscore: fully unsupervised on all training rows (contaminated, realistic).
        # AE/OCSVM: semi-supervised novelty detection on rows labelled normal.
        fit_X = normal_tr if name in ("autoencoder", "one_class_svm") else Xtr
        model.fit(fit_X)
        model.calibrate(Xva, yva)
        t0 = time.perf_counter()
        scores = model.score(Xte)
        infer = (time.perf_counter() - t0) / len(Xte) * 1e3
        pred = (scores >= model.threshold).astype(int)
        m = evaluate(yte, pred, scores, groups)
        m.update(train_seconds=round(model.train_seconds, 3), inference_ms_per_sample=round(infer, 5),
                 threshold=round(float(model.threshold or 0.0), 5))
        results[name] = m
        meta = {"dataset_source": source, "rows_train": int(len(fit_X)), "rows_val": int(len(Xva)),
                "rows_test": int(len(Xte)), "features": FEATURES, "seed": args.seed,
                "split": "temporal 60/20/20 per server", "fit_rows": "normal-only" if fit_X is normal_tr else "all"}
        entries[name] = registry.register(model, m, meta, activate=False)
        print(f"{name:18s} P={m['precision']:.3f} R={m['recall']:.3f} F1={m['f1']:.3f} "
              f"FPR={m['false_positive_rate']:.4f} PR-AUC={m['pr_auc']} event_recall={m['event_recall']}")

    # Each model name gets its newly trained version activated (older versions stay for rollback).
    # Which *algorithm* runs online is a deployment choice (OPSMIND_ACTIVE_DETECTOR, default
    # isolation_forest: fully unsupervised, needs no labelled-normal data, no torch at runtime).
    for name, entry in entries.items():
        registry.activate(name, entry.model_version)
    best = max(results, key=lambda k: results[k]["f1"])
    report = {
        "generated_at": pd.Timestamp.utcnow().isoformat(), "dataset_source": source,
        "hardware": {"platform": platform.platform(), "processor": platform.processor(), "python": platform.python_version()},
        "data": {"rows": int(len(df)), "anomaly_fraction": round(float(df.is_anomaly.mean()), 4),
                 "servers": int(df.server.nunique()), "test_rows": int(len(test))},
        "models": results, "best_by_test_f1": best,
        "notes": ["Synthetic labelled data; results do not represent production performance.",
                  "Thresholds chosen on validation split, metrics reported on unseen test split.",
                  "z-score baseline uses fixed |z|>=3 threshold (no tuning).",
                  "Autoencoder and One-Class SVM are fit on rows labelled normal (semi-supervised); "
                  "Isolation Forest and z-score are fit on all training rows (unsupervised), so the comparison "
                  "favours the semi-supervised models, which need labelled normal data in practice."],
    }
    out = Path(args.report_dir)
    out.mkdir(parents=True, exist_ok=True)
    (out / "ml_evaluation.json").write_text(json.dumps(report, indent=2))
    (out / "ml_evaluation.md").write_text(to_markdown(report))
    print(f"best test F1: {best}; report -> {out/'ml_evaluation.md'}")
    return report


def to_markdown(r: dict) -> str:
    lines = ["# Anomaly detection evaluation (measured)", "",
             f"Generated: {r['generated_at']}  ", f"Dataset: `{r['dataset_source']}` — {r['data']['rows']} rows, "
             f"{r['data']['servers']} servers, {r['data']['anomaly_fraction']:.2%} anomalous  ",
             f"Hardware: {r['hardware']['platform']} / Python {r['hardware']['python']}", "",
             "| Model | Precision | Recall | F1 | FPR | PR-AUC | Event recall | Mean detect latency (s) | Train (s) | Infer (ms/sample) |",
             "|---|---|---|---|---|---|---|---|---|---|"]
    for k, m in r["models"].items():
        lines.append(f"| {k}{' (best F1)' if k == r['best_by_test_f1'] else ''} | {m['precision']} | {m['recall']} | {m['f1']} | "
                     f"{m['false_positive_rate']} | {m['pr_auc']} | {m['event_recall']} ({m['events_detected']}/{m['events']}) | "
                     f"{m['mean_detection_latency_s']} | {m['train_seconds']} | {m['inference_ms_per_sample']} |")
    lines += ["", "## Confusion matrices (test split)", ""]
    for k, m in r["models"].items():
        c = m["confusion_matrix"]
        lines.append(f"- **{k}**: TN={c['tn']} FP={c['fp']} FN={c['fn']} TP={c['tp']}")
    lines += ["", "## Notes", ""] + [f"- {n}" for n in r["notes"]]
    return "\n".join(lines) + "\n"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--steps", type=int, default=8000)
    ap.add_argument("--servers", type=int, default=4)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--data", help="CSV with labelled telemetry (columns as synthetic generator)")
    ap.add_argument("--model-dir", default="artifacts/models")
    ap.add_argument("--report-dir", default="reports")
    run(ap.parse_args())


if __name__ == "__main__":
    np.set_printoptions(precision=4)
    main()
