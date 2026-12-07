"""Shared utilities for CARA model training: metrics, reproducibility, artefact saving and model cards.

Every trained model is saved to ``ml/models/<model_name>/`` with:
  - model file(s)                 (``model.joblib`` for scikit-learn / XGBoost, ``model.keras`` for Keras)
  - ``metrics.json``              genuine test-set metrics + baselines + cross-validation folds
  - ``predictions.csv``           held-out predictions (actual vs predicted) for every fold
  - ``model_card.md``             purpose, data, features, method, metrics, limitations
  - ``figures/*.png``             actual-vs-predicted, feature importance, learning curves

Model naming convention: ``cara_<twin>_<component>_<task>_<algorithm>_v<version>``
  twin      : veh (Vehicle twin) | drv (Driver twin) | env (Environment twin)
  component : battery | engine | brake | tire | wellness | stress | risk
  task      : soh | rul | health | class
  algorithm : rf (Random Forest) | xgb (XGBoost) | lstm (LSTM) | weighted (rule-based)
"""

from __future__ import annotations

import json
import os
import random
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")  # headless: figures are written to files only
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parents[2]
PROCESSED_DIR = REPO_ROOT / "dataset" / "processed"
MODELS_DIR = REPO_ROOT / "ml" / "models"
SEED = 42

sys.path.insert(0, str(REPO_ROOT / "ml" / "preprocessing"))
from common import _jsonable, get_logger  # noqa: E402,F401  (re-exported)


def set_seed(seed: int = SEED) -> None:
    """Fix every random source we use so results are reproducible."""
    os.environ["PYTHONHASHSEED"] = str(seed)
    random.seed(seed)
    np.random.seed(seed)
    if "tensorflow" in sys.modules:  # only seed TensorFlow if the caller already uses it (avoids a slow import)
        import tensorflow as tf

        tf.keras.utils.set_random_seed(seed)
        tf.config.experimental.enable_op_determinism()


def processed(*parts: str) -> Path:
    p = PROCESSED_DIR.joinpath(*parts)
    if not p.exists():
        raise FileNotFoundError(f"{p} not found: run `python ml/preprocessing/run_all.py` first.")
    return p


def model_dir(name: str) -> Path:
    d = MODELS_DIR / name
    (d / "figures").mkdir(parents=True, exist_ok=True)
    return d


def regression_metrics(y_true, y_pred) -> dict[str, float]:
    y_true, y_pred = np.asarray(y_true, float), np.asarray(y_pred, float)
    return {"mae": float(mean_absolute_error(y_true, y_pred)),
            "rmse": float(np.sqrt(mean_squared_error(y_true, y_pred))),
            "r2": float(r2_score(y_true, y_pred)) if len(y_true) > 1 else float("nan"),
            "n": int(len(y_true))}


def cmapss_score(y_true, y_pred) -> float:
    """PHM08 asymmetric scoring function for RUL (late predictions penalised more). Lower is better."""
    d = np.asarray(y_pred, float) - np.asarray(y_true, float)
    return float(np.sum(np.where(d < 0, np.exp(-d / 13) - 1, np.exp(d / 10) - 1)))


def save_json(obj: Any, path: Path) -> None:
    path.write_text(json.dumps(_jsonable(obj), indent=2), encoding="utf-8")


def plot_actual_vs_predicted(y_true, y_pred, path: Path, title: str, unit: str, groups=None) -> None:
    fig, ax = plt.subplots(figsize=(5.5, 5))
    y_true, y_pred = np.asarray(y_true), np.asarray(y_pred)
    if groups is None:
        ax.scatter(y_true, y_pred, s=12, alpha=0.6)
    else:
        for g in pd.unique(groups):
            m = np.asarray(groups) == g
            ax.scatter(y_true[m], y_pred[m], s=14, alpha=0.7, label=str(g))
        ax.legend(fontsize=8, title="held-out group")
    lo, hi = float(min(y_true.min(), y_pred.min())), float(max(y_true.max(), y_pred.max()))
    ax.plot([lo, hi], [lo, hi], "k--", lw=1, label="ideal")
    ax.set_xlabel(f"Actual ({unit})")
    ax.set_ylabel(f"Predicted ({unit})")
    ax.set_title(title, fontsize=10)
    fig.tight_layout()
    fig.savefig(path, dpi=150)
    plt.close(fig)


def plot_feature_importance(names, values, path: Path, title: str, top: int = 20) -> None:
    s = pd.Series(values, index=names).sort_values().tail(top)
    fig, ax = plt.subplots(figsize=(6, max(2.5, 0.3 * len(s))))
    ax.barh(s.index, s.values)
    ax.set_title(title, fontsize=10)
    ax.set_xlabel("importance")
    fig.tight_layout()
    fig.savefig(path, dpi=150)
    plt.close(fig)


def plot_history(history: dict, path: Path, title: str) -> None:
    fig, ax = plt.subplots(figsize=(6, 4))
    for k, v in history.items():
        ax.plot(v, label=k)
    ax.set_xlabel("epoch")
    ax.set_ylabel("loss")
    ax.set_title(title, fontsize=10)
    ax.legend()
    fig.tight_layout()
    fig.savefig(path, dpi=150)
    plt.close(fig)


def write_model_card(path: Path, *, name: str, model_id: str, title: str, purpose: str, data: str, match: str,
                     features: list[str], target: str, method: str, validation: str, metrics_md: str,
                     limitations: list[str], files: list[str]) -> None:
    feats = "\n".join(f"- `{f}`" for f in features)
    lims = "\n".join(f"- {x}" for x in limitations)
    fl = "\n".join(f"- `{f}`" for f in files)
    path.write_text(f"""# {model_id} · `{name}`

**{title}**

Generated {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')} by the CARA training pipeline. All numbers
below are genuine held-out results produced by the training script; nothing is hand-entered.

## Purpose
{purpose}

## Training data
{data}

**Data status:** {match}

## Target
{target}

## Features
{feats}

## Method
{method}

## Validation
{validation}

## Results
{metrics_md}

## Limitations
{lims}

## Files
{fl}
""", encoding="utf-8")


def metrics_table(rows: dict[str, dict[str, float]], cols=("mae", "rmse", "r2")) -> str:
    head = "| Model | " + " | ".join(c.upper() if c != "r2" else "R²" for c in cols) + " |"
    sep = "|---" * (len(cols) + 1) + "|"
    body = "\n".join(f"| {k} | " + " | ".join(f"{v.get(c, float('nan')):.3f}" for c in cols) + " |" for k, v in rows.items())
    return "\n".join([head, sep, body])
