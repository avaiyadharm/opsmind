"""CPU/memory forecasting: LSTM vs. persistence and moving-average baselines.

    python -m ml_engine.forecasting --target cpu_usage --horizon 6

LSTM: input = last ``lookback`` scaled values, output = next ``horizon`` values
(direct multi-step). Scaling statistics come from the training split only.
We keep the LSTM only if it beats the baselines on the held-out test split; the
verdict is written to reports/forecast_evaluation.json.
"""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import numpy as np

from ml_engine.synthetic import GeneratorConfig, TelemetryGenerator, default_profiles


def windows(series: np.ndarray, lookback: int, horizon: int) -> tuple[np.ndarray, np.ndarray]:
    """Sliding-window sequence generation. O(n·(lookback+horizon))."""
    n = len(series) - lookback - horizon + 1
    X = np.stack([series[i:i + lookback] for i in range(n)])
    Y = np.stack([series[i + lookback:i + lookback + horizon] for i in range(n)])
    return X, Y


def persistence(X: np.ndarray, horizon: int) -> np.ndarray:
    return np.repeat(X[:, -1:], horizon, axis=1)


def moving_average(X: np.ndarray, horizon: int, k: int = 12) -> np.ndarray:
    return np.repeat(X[:, -k:].mean(axis=1, keepdims=True), horizon, axis=1)


def mae_rmse(y: np.ndarray, p: np.ndarray) -> dict[str, float]:
    return {"mae": round(float(np.abs(y - p).mean()), 4), "rmse": round(float(np.sqrt(((y - p) ** 2).mean())), 4)}


class LSTMForecaster:
    def __init__(self, lookback: int = 36, horizon: int = 6, hidden: int = 32, seed: int = 42) -> None:
        import torch
        from torch import nn

        torch.manual_seed(seed)
        self.lookback, self.horizon = lookback, horizon

        class Net(nn.Module):
            def __init__(self) -> None:
                super().__init__()
                self.lstm = nn.LSTM(1, hidden, batch_first=True, num_layers=1)
                self.head = nn.Linear(hidden, horizon)

            def forward(self, x):
                out, _ = self.lstm(x.unsqueeze(-1))
                return self.head(out[:, -1])

        self.net = Net()
        self.mu = 0.0
        self.sd = 1.0

    def fit(self, Xtr, Ytr, Xva, Yva, epochs: int = 15, batch: int = 256, lr: float = 2e-3) -> list[dict]:
        import torch

        self.mu, self.sd = float(Xtr.mean()), float(Xtr.std() or 1.0)
        f = lambda a: torch.from_numpy(((a - self.mu) / self.sd).astype(np.float32))  # noqa: E731
        xt, yt, xv, yv = f(Xtr), f(Ytr), f(Xva), f(Yva)
        opt = torch.optim.Adam(self.net.parameters(), lr=lr)
        loss_fn = torch.nn.MSELoss()
        hist, best, best_state = [], float("inf"), None
        for ep in range(epochs):
            self.net.train()
            perm = torch.randperm(len(xt))
            for i in range(0, len(xt), batch):
                idx = perm[i:i + batch]
                opt.zero_grad()
                loss = loss_fn(self.net(xt[idx]), yt[idx])
                loss.backward()
                opt.step()
            self.net.eval()
            with torch.no_grad():
                vl = loss_fn(self.net(xv), yv).item()
            hist.append({"epoch": ep, "val_loss": vl})
            if vl < best:
                best, best_state = vl, {k: v.clone() for k, v in self.net.state_dict().items()}
        if best_state:
            self.net.load_state_dict(best_state)
        return hist

    def predict(self, X: np.ndarray) -> np.ndarray:
        import torch

        with torch.no_grad():
            out = self.net(torch.from_numpy(((X - self.mu) / self.sd).astype(np.float32))).numpy()
        return out * self.sd + self.mu  # inverse transform


def run(target: str = "cpu_usage", lookback: int = 36, horizon: int = 6, steps: int = 8000, seed: int = 42,
        report_dir: str = "reports") -> dict:
    df = TelemetryGenerator(GeneratorConfig(steps=steps, seed=seed)).generate(default_profiles(1))
    s = df[target].to_numpy(dtype=float)
    n = len(s)
    a, b = int(n * 0.6), int(n * 0.8)
    (Xtr, Ytr), (Xva, Yva), (Xte, Yte) = (windows(x, lookback, horizon) for x in (s[:a], s[a:b], s[b:]))
    res: dict = {"target": target, "lookback": lookback, "horizon": horizon, "interval_seconds": 5,
                 "test_windows": int(len(Xte)), "dataset_source": "synthetic:opsmind-generator-v1",
                 "persistence": mae_rmse(Yte, persistence(Xte, horizon)),
                 "moving_average": mae_rmse(Yte, moving_average(Xte, horizon))}
    try:
        t0 = time.perf_counter()
        model = LSTMForecaster(lookback, horizon, seed=seed)
        model.fit(Xtr, Ytr, Xva, Yva)
        res["lstm"] = mae_rmse(Yte, model.predict(Xte))
        res["lstm"]["train_seconds"] = round(time.perf_counter() - t0, 2)
        best_base = min(res["persistence"]["mae"], res["moving_average"]["mae"])
        res["lstm_beats_baselines"] = res["lstm"]["mae"] < best_base
        res["verdict"] = ("keep LSTM" if res["lstm_beats_baselines"]
                          else "LSTM does not beat simple baselines on this data; use baseline in production")
    except ImportError:
        res["lstm"] = None
        res["verdict"] = "torch not installed; LSTM not evaluated"
    Path(report_dir).mkdir(parents=True, exist_ok=True)
    Path(report_dir, "forecast_evaluation.json").write_text(json.dumps(res, indent=2))
    return res


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--target", default="cpu_usage")
    ap.add_argument("--horizon", type=int, default=6)
    ap.add_argument("--lookback", type=int, default=36)
    a = ap.parse_args()
    print(json.dumps(run(a.target, a.lookback, a.horizon), indent=2))
