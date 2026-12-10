"""Dense autoencoder (PyTorch) for multivariate telemetry anomaly detection.

encoder: d -> 32 -> 16 -> 6 (latent)   decoder: 6 -> 16 -> 32 -> d
Trained with MSE on normal data; validation split for early stopping; the best
checkpoint (lowest val loss) is restored at the end.
"""

from __future__ import annotations

import copy

import numpy as np


def _torch():
    import torch
    from torch import nn

    return torch, nn


def build(d: int, latent: int = 6):
    from ml_engine.models.ae_net import DenseAutoencoder

    return DenseAutoencoder(d, latent)


def train_autoencoder(X: np.ndarray, epochs: int = 40, lr: float = 1e-3, batch_size: int = 256,
                      patience: int = 6, seed: int = 42, latent: int = 6):
    torch, nn = _torch()
    torch.manual_seed(seed)
    rng = np.random.default_rng(seed)
    X = np.clip(X, -20, 20).astype(np.float32)
    perm = rng.permutation(len(X))
    n_val = max(1, int(0.15 * len(X)))
    Xv, Xt = torch.from_numpy(X[perm[:n_val]]), torch.from_numpy(X[perm[n_val:]])
    net = build(X.shape[1], latent)
    opt = torch.optim.Adam(net.parameters(), lr=lr)
    loss_fn = nn.MSELoss()
    best, best_state, bad = float("inf"), None, 0
    history = []
    for epoch in range(epochs):
        net.train()
        idx = torch.randperm(len(Xt))
        tl = 0.0
        for i in range(0, len(Xt), batch_size):
            xb = Xt[idx[i:i + batch_size]]
            opt.zero_grad()
            loss = loss_fn(net(xb), xb)
            loss.backward()
            opt.step()
            tl += loss.item() * len(xb)
        net.eval()
        with torch.no_grad():
            vl = loss_fn(net(Xv), Xv).item()
        history.append({"epoch": epoch, "train_loss": tl / len(Xt), "val_loss": vl})
        if vl < best - 1e-5:
            best, best_state, bad = vl, copy.deepcopy(net.state_dict()), 0  # checkpoint
        else:
            bad += 1
            if bad >= patience:
                break
    if best_state is not None:
        net.load_state_dict(best_state)
    net.eval()
    return net, history


def reconstruction_error(net, X: np.ndarray) -> np.ndarray:
    torch, _ = _torch()
    with torch.no_grad():
        x = torch.from_numpy(np.clip(X, -20, 20).astype(np.float32))
        return ((net(x) - x) ** 2).mean(dim=1).numpy()
