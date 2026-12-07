"""Shared paths and helpers for CARA dataset preprocessing.

Every preprocessing module reads only from ``dataset/<domain>/<name>/raw|extracted`` (never modified) and writes to
``dataset/processed/<name>/``. Each module also writes a ``quality_report.json`` describing row counts, dropped or
corrected rows, and every assumption it made, so that downstream model training can cite exactly what was done.
"""

from __future__ import annotations

import json
import logging
import math
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

REPO_ROOT = Path(__file__).resolve().parents[2]
DATASET_DIR = REPO_ROOT / "dataset"
PROCESSED_DIR = DATASET_DIR / "processed"

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")


def get_logger(name: str) -> logging.Logger:
    return logging.getLogger(name)


def raw_path(*parts: str) -> Path:
    """Path inside dataset/. Raises if it does not exist, so a missing download fails loudly."""
    p = DATASET_DIR.joinpath(*parts)
    if not p.exists():
        raise FileNotFoundError(f"Expected input not found: {p}. See dataset/README.md for the download source.")
    return p


def output_dir(name: str) -> Path:
    d = PROCESSED_DIR / name
    d.mkdir(parents=True, exist_ok=True)
    return d


def write_csv(df: pd.DataFrame, path: Path, log: logging.Logger) -> None:
    df.to_csv(path, index=False)
    log.info("wrote %s (%d rows, %d columns)", path.relative_to(REPO_ROOT), len(df), df.shape[1])


def _jsonable(o: Any) -> Any:
    if isinstance(o, dict):
        return {str(k): _jsonable(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [_jsonable(v) for v in o]
    if isinstance(o, (np.integer,)):
        return int(o)
    if isinstance(o, (np.floating, float)):
        f = float(o)
        return None if math.isnan(f) or math.isinf(f) else round(f, 6)
    if isinstance(o, (np.bool_,)):
        return bool(o)
    if isinstance(o, (pd.Timestamp, datetime)):
        return o.isoformat()
    return o


def write_report(name: str, report: dict[str, Any], log: logging.Logger) -> Path:
    report = {"dataset": name, "generated_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"), **report}
    path = output_dir(name) / "quality_report.json"
    path.write_text(json.dumps(_jsonable(report), indent=2), encoding="utf-8")
    log.info("wrote %s", path.relative_to(REPO_ROOT))
    return path


def percentile_profile(s: pd.Series) -> dict[str, float | None]:
    """Robust value profile used for input-validation ranges."""
    s = pd.to_numeric(s, errors="coerce").dropna()
    if s.empty:
        return {"count": 0}
    q = s.quantile([0.0, 0.01, 0.5, 0.99, 1.0])
    return {"count": int(s.size), "min": q[0.0], "p01": q[0.01], "median": q[0.5], "p99": q[0.99], "max": q[1.0],
            "mean": s.mean()}
