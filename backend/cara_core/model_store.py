"""Loads trained model bundles from ml/models/<name>/ once and caches them.

Only files produced by the CARA training scripts are loaded (joblib bundles written by ml/training). joblib uses
pickle, so never point CARA_MODELS_DIR at files from an untrusted source.
"""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

import joblib

from .config import MODELS_DIR


class ModelNotAvailable(RuntimeError):
    """Raised when a model's files are missing (for example, training has not been run)."""


def model_path(name: str, filename: str) -> Path:
    p = MODELS_DIR / name / filename
    if not p.exists():
        raise ModelNotAvailable(f"{p} not found: run `python ml/run_training_pipeline.py` first")
    return p


@lru_cache(maxsize=None)
def load_bundle(name: str, filename: str = "model.joblib") -> dict:
    return joblib.load(model_path(name, filename))


@lru_cache(maxsize=None)
def load_json(name: str, filename: str) -> dict:
    return json.loads(model_path(name, filename).read_text(encoding="utf-8"))
