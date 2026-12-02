"""Train and evaluate Module 2 mature block yield forecasting & peer baseline models.

Strict temporal split:
- Train: <= 2022
- Validation: 2023 (hyperparameter & model selection ONLY here)
- Test: 2024 (evaluated once after selection)

Usage:
  C:\\AgriNexaData\\venv\\Scripts\\python.exe -I -m ml.feature2.train_eval
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import random
from collections import defaultdict
from pathlib import Path

import numpy as np
import torch
import torch.nn as nn

from .prepare import build_mature_panel, load_raw_sources


def eval_predictions(y_true: np.ndarray, y_pred: np.ndarray) -> dict:
    err = y_pred - y_true
    abs_err = np.abs(err)
    mae = float(np.mean(abs_err))
    rmse = float(np.sqrt(np.mean(err ** 2)))
    ss_res = float(np.sum(err ** 2))
    ss_tot = float(np.sum((y_true - np.mean(y_true)) ** 2))
    r2 = 1.0 - (ss_res / ss_tot) if ss_tot > 0 else 0.0
    within_03 = float(np.mean(abs_err <= 0.30))
    within_05 = float(np.mean(abs_err <= 0.50))
    bias = float(np.mean(err))
    return {
        "n": int(len(y_true)),
        "mae": round(mae, 4),
        "rmse": round(rmse, 4),
        "r2": round(r2, 4),
        "bias": round(bias, 4),
        "within_0_30_t_ha": round(within_03, 4),
        "within_0_50_t_ha": round(within_05, 4),
    }


def fit_ridge(X_tr: np.ndarray, y_tr: np.ndarray, alpha: float) -> tuple[np.ndarray, float, np.ndarray, np.ndarray]:
    mean = X_tr.mean(axis=0)
    std = np.where(X_tr.std(axis=0) < 1e-8, 1.0, X_tr.std(axis=0))
    Xn = (X_tr - mean) / std
    y_mean = float(y_tr.mean())
    yc = y_tr - y_mean
    d = Xn.shape[1]
    w = np.linalg.solve(Xn.T @ Xn + alpha * np.eye(d), Xn.T @ yc)
    return w, y_mean, mean, std


def predict_ridge(X: np.ndarray, w: np.ndarray, bias: float, mean: np.ndarray, std: np.ndarray) -> np.ndarray:
    pred = ((X - mean) / std) @ w + bias
    return np.clip(pred, 0.0, None)


class TabularYieldNet(nn.Module):
    def __init__(self, in_dim: int, hidden: int = 64, dropout: float = 0.15):
        super().__init__()
        self.net = nn.Sequential(
            nn.Linear(in_dim, hidden),
            nn.SiLU(),
            nn.Dropout(dropout),
            nn.Linear(hidden, hidden // 2),
            nn.SiLU(),
            nn.Linear(hidden // 2, 1),
        )

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        return self.net(x).squeeze(-1)


def fit_mlp(X_tr: np.ndarray, y_tr: np.ndarray, X_va: np.ndarray, y_va: np.ndarray,
            seed: int = 42, epochs: int = 160, lr: float = 2e-3, wd: float = 1e-3) -> dict:
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)

    mean = X_tr.mean(axis=0)
    std = np.where(X_tr.std(axis=0) < 1e-8, 1.0, X_tr.std(axis=0))
    Xt = torch.tensor((X_tr - mean) / std, dtype=torch.float32)
    yt = torch.tensor(y_tr, dtype=torch.float32)
    Xv = torch.tensor((X_va - mean) / std, dtype=torch.float32)

    model = TabularYieldNet(X_tr.shape[1])
    opt = torch.optim.AdamW(model.parameters(), lr=lr, weight_decay=wd)
    loss_fn = nn.HuberLoss(delta=0.4)

    best_val_mae = float("inf")
    best_state = None
    best_epoch = 0

    n = len(Xt)
    bs = 128
    for ep in range(1, epochs + 1):
        model.train()
        perm = torch.randperm(n)
        for i in range(0, n, bs):
            idx = perm[i:i + bs]
            opt.zero_grad()
            loss = loss_fn(model(Xt[idx]), yt[idx])
            loss.backward()
            opt.step()

        model.eval()
        with torch.no_grad():
            vp = np.clip(model(Xv).numpy(), 0.0, None)
        v_mae = float(np.mean(np.abs(vp - y_va)))
        if v_mae < best_val_mae:
            best_val_mae = v_mae
            best_epoch = ep
            best_state = {k: v.clone() for k, v in model.state_dict().items()}

    model.load_state_dict(best_state)
    model.eval()
    return {
        "model": model,
        "mean": mean,
        "std": std,
        "best_epoch": best_epoch,
        "best_val_mae": best_val_mae,
    }


def predict_mlp(mlp_bundle: dict, X: np.ndarray) -> np.ndarray:
    Xn = (X - mlp_bundle["mean"]) / mlp_bundle["std"]
    with torch.no_grad():
        pred = mlp_bundle["model"](torch.tensor(Xn, dtype=torch.float32)).numpy()
    return np.clip(pred, 0.0, None)


def train_and_evaluate(out_run_dir: Path, out_report_dir: Path) -> dict:
    raw = load_raw_sources()
    panel = build_mature_panel(raw, train_end_year=2022)
    rows = panel["rows"]
    feat_names = panel["feature_names"]

    def _xy(split_name: str):
        sub = [r for r in rows if r["split"] == split_name]
        X = np.array([[r["features"][c] for c in feat_names] for r in sub], dtype=np.float64)
        y = np.array([r["target_yield_t_ha"] for r in sub], dtype=np.float64)
        return sub, X, y

    tr_rows, X_tr, y_tr = _xy("train")
    va_rows, X_va, y_va = _xy("val")
    te_rows, X_te, y_te = _xy("test")

    idx_map = {c: i for i, c in enumerate(feat_names)}

    # Simple baselines
    baselines = {}
    for b_name, col in [
        ("baseline_lag12m", "lag_12m"),
        ("baseline_roll3m", "roll_3m"),
        ("baseline_peer_age_month", "peer_age_month"),
    ]:
        col_i = idx_map[col]
        baselines[b_name] = {
            "val": eval_predictions(y_va, X_va[:, col_i]),
            "test": eval_predictions(y_te, X_te[:, col_i]),
        }

    # Tune Ridge alpha strictly on val 2023
    best_alpha, best_ridge, best_ridge_val = None, None, float("inf")
    for alpha in (1.0, 5.0, 10.0, 25.0, 50.0, 100.0, 250.0):
        w, b, mu, sd = fit_ridge(X_tr, y_tr, alpha)
        vp = predict_ridge(X_va, w, b, mu, sd)
        mae = float(np.mean(np.abs(vp - y_va)))
        if mae < best_ridge_val:
            best_ridge_val = mae
            best_alpha = alpha
            best_ridge = (w, b, mu, sd)

    w, b, mu, sd = best_ridge
    ridge_val_pred = predict_ridge(X_va, w, b, mu, sd)
    ridge_test_pred = predict_ridge(X_te, w, b, mu, sd)

    # Fit PyTorch Tabular MLP (early stopping on val 2023)
    mlp = fit_mlp(X_tr, y_tr, X_va, y_va)
    mlp_val_pred = predict_mlp(mlp, X_va)
    mlp_test_pred = predict_mlp(mlp, X_te)

    candidates = {
        f"ridge_alpha_{best_alpha:g}": {
            "val": eval_predictions(y_va, ridge_val_pred),
            "test": eval_predictions(y_te, ridge_test_pred),
        },
        f"tabular_mlp_ep{mlp['best_epoch']}": {
            "val": eval_predictions(y_va, mlp_val_pred),
            "test": eval_predictions(y_te, mlp_test_pred),
        },
    }

    winner_key = min(candidates, key=lambda k: candidates[k]["val"]["mae"])
    winner_is_ridge = winner_key.startswith("ridge")
    winner_test_pred = ridge_test_pred if winner_is_ridge else mlp_test_pred

    # Per-block test diagnostics
    blk_err = defaultdict(list)
    for r, yt, yp in zip(te_rows, y_te, winner_test_pred):
        blk_err[r["block_id"]].append(abs(float(yp) - float(yt)))
    worst_blocks = sorted(
        [{"block_id": blk, "test_mae": round(sum(e) / len(e), 4)} for blk, e in blk_err.items()],
        key=lambda x: x["test_mae"],
        reverse=True,
    )[:5]

    # Top standardized coefficients from Ridge (for explainability)
    top_drivers = sorted(
        [{"feature": f, "coef": round(float(c), 4)} for f, c in zip(feat_names, w)],
        key=lambda x: abs(x["coef"]),
        reverse=True,
    )[:10]

    # Save artifacts
    out_run_dir.mkdir(parents=True, exist_ok=True)
    out_report_dir.mkdir(parents=True, exist_ok=True)

    ridge_artifact = {
        "feature_names": feat_names,
        "mean": mu.tolist(),
        "std": sd.tolist(),
        "weights": w.tolist(),
        "bias": float(b),
        "alpha": float(best_alpha),
        "seed_types": panel["seed_types"],
    }
    (out_run_dir / "ridge_model.json").write_text(json.dumps(ridge_artifact, indent=2), encoding="utf-8")
    torch.save({
        "state_dict": mlp["model"].state_dict(),
        "feature_names": feat_names,
        "mean": mlp["mean"].tolist(),
        "std": mlp["std"].tolist(),
        "best_epoch": mlp["best_epoch"],
    }, out_run_dir / "mlp_model.pt")
    (out_run_dir / "peer_curves.json").write_text(json.dumps({
        "age_median_train": panel["age_median_train"],
        "age_month_median_train": panel["age_month_median_train"],
        "global_train_median": panel["global_train_median"],
    }, indent=2), encoding="utf-8")

    summary = {
        "split_counts": {
            "train_le_2022": len(tr_rows),
            "val_2023": len(va_rows),
            "test_2024": len(te_rows),
            "skipped_insufficient_history": panel["skipped_insufficient_history"],
        },
        "baselines": baselines,
        "models": candidates,
        "selected_by_val_mae": winner_key,
        "worst_test_blocks": worst_blocks,
        "top_ridge_standardized_drivers": top_drivers,
    }
    artifact_bytes = (out_run_dir / ("ridge_model.json" if winner_is_ridge else "mlp_model.pt")).read_bytes()
    summary["artifact_sha256"] = hashlib.sha256(artifact_bytes).hexdigest()

    (out_run_dir / "eval_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    (out_report_dir / "eval_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return summary


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run-dir", default=r"C:\AgriNexaData\runs\feature2\yield_baseline_v1")
    ap.add_argument("--report-dir", default="reports/module2")
    args = ap.parse_args()
    res = train_and_evaluate(Path(args.run_dir), Path(args.report_dir))
    print(json.dumps(res, indent=2))


if __name__ == "__main__":
    main()
