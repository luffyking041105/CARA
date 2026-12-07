"""Train M12 cara_drv_stress_rf_v1: physiological driving-stress classifier (low / medium / high), PhysioNet drivedb.

Data      : REAL physiology from 9 real drives that pass the protocol checks (drivedb_segment_labels.py).
Labels    : rest = low, highway = medium, city = high (the source study's stress ratings of the drive periods).
Baseline  : physiology differs a lot between people, so every feature is expressed RELATIVE to the driver's own first
            rest period (rest1 median): CARA would record this at the start of a journey while parked. rest1
            windows are therefore used ONLY as the baseline, never as training or test examples; "low" examples
            come from the final rest (rest2).
Features  : 60-s windows of heart rate, foot skin conductance (GSR), respiration and EMG: mean, std, slope, each
            minus the rest1 median; plus heart-rate and foot-GSR means as ratios to rest1. (Hand GSR is missing
            in drive13, so it is not used.)
Validation: leave-one-record-out (each fold holds out one whole drive); hyperparameters selected by an inner
            leave-one-record-out on the training drives only (nested). drivedb does not identify drivers; if one
            person drove several records, results may be optimistic.
Baselines : majority class; heart rate only (logistic regression); logistic regression on all features.

Run from the repository root:  python ml/training/driver/train_driver_stress_rf.py
"""

from __future__ import annotations

import json
import sys
from itertools import product
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import joblib  # noqa: E402
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from sklearn.ensemble import RandomForestClassifier  # noqa: E402
from sklearn.linear_model import LogisticRegression  # noqa: E402
from sklearn.metrics import (ConfusionMatrixDisplay, accuracy_score, classification_report,  # noqa: E402
                             confusion_matrix, f1_score)
from sklearn.pipeline import make_pipeline  # noqa: E402
from sklearn.preprocessing import StandardScaler  # noqa: E402

from common_training import SEED, get_logger, model_dir, plot_feature_importance, processed, save_json, set_seed, \
    write_model_card  # noqa: E402

log = get_logger("driver_stress")
NAME, MODEL_ID = "cara_drv_stress_rf_v1", "M12"
CLASSES = ["low", "medium", "high"]
SIGNALS = ["hr_bpm", "foot_gsr", "resp", "emg_rms"]
RAW = [f"{s}_{k}" for s in SIGNALS for k in ("mean", "std", "slope_per_min")]
RATIOS = ["hr_bpm_mean", "foot_gsr_mean"]
GRID = {"n_estimators": [300], "max_depth": [None, 6], "min_samples_leaf": [1, 5], "max_features": ["sqrt", 0.5]}


def baseline_features(win: pd.DataFrame, baseline: dict) -> pd.DataFrame:
    """Features relative to the driver's rest baseline (baseline = rest1 medians of RAW columns)."""
    X = pd.DataFrame(index=win.index)
    for c in RAW:
        X[f"{c}_delta"] = win[c] - baseline[c]
    for c in RATIOS:
        X[f"{c}_ratio"] = win[c] / baseline[c] if baseline[c] else np.nan
    return X


def build() -> tuple[pd.DataFrame, pd.Series, pd.Series, dict]:
    w = pd.read_csv(processed("driver_drivedb", "window_labels.csv"))
    w = w[w["segment"].notna()]
    parts, baselines = [], {}
    for rec, g in w.groupby("record"):
        base = g[g["segment"] == "rest1"][RAW].median().to_dict()
        baselines[rec] = base
        ex = g[g["segment"] != "rest1"]
        parts.append(pd.concat([ex[["record", "segment", "stress_level"]], baseline_features(ex, base)], axis=1))
    d = pd.concat(parts, ignore_index=True).dropna()
    feats = [c for c in d.columns if c not in ("record", "segment", "stress_level")]
    return d[feats], d["stress_level"], d["record"], baselines


def scores(y, p) -> dict:
    rep = classification_report(y, p, labels=CLASSES, output_dict=True, zero_division=0)
    return {"accuracy": accuracy_score(y, p), "macro_f1": f1_score(y, p, labels=CLASSES, average="macro", zero_division=0),
            "per_class": {c: {k: rep[c][k] for k in ("precision", "recall", "f1-score", "support")} for c in CLASSES}}


def rf(p):
    return RandomForestClassifier(random_state=SEED, n_jobs=-1, class_weight="balanced", **p)


def select(X, y, groups) -> dict:
    best, best_f1 = None, -1.0
    for vals in product(*GRID.values()):
        p = dict(zip(GRID, vals))
        preds = pd.Series(index=y.index, dtype=object)
        for g in groups.unique():
            tr, te = groups != g, groups == g
            preds[te] = rf(p).fit(X[tr], y[tr]).predict(X[te])
        f1 = f1_score(y, preds, labels=CLASSES, average="macro")
        if f1 > best_f1:
            best, best_f1 = p, f1
    return best


def main() -> None:
    set_seed()
    X, y, groups, baselines = build()
    log.info("examples %d from %d drives: %s", len(X), groups.nunique(), y.value_counts().to_dict())
    pred = {k: pd.Series(index=y.index, dtype=object) for k in ("majority", "hr_only", "logistic", "rf")}
    chosen = {}
    hr_cols = ["hr_bpm_mean_delta", "hr_bpm_mean_ratio"]
    for g in sorted(groups.unique()):
        tr, te = groups != g, groups == g
        pred["majority"][te] = y[tr].mode()[0]
        pred["hr_only"][te] = make_pipeline(StandardScaler(), LogisticRegression(max_iter=2000, class_weight="balanced")) \
            .fit(X.loc[tr, hr_cols], y[tr]).predict(X.loc[te, hr_cols])
        pred["logistic"][te] = make_pipeline(StandardScaler(), LogisticRegression(max_iter=2000, class_weight="balanced")) \
            .fit(X[tr], y[tr]).predict(X[te])
        p = select(X[tr], y[tr], groups[tr])
        chosen[g] = p
        pred["rf"][te] = rf(p).fit(X[tr], y[tr]).predict(X[te])
        log.info("fold %s: params %s, macro-F1 on held-out drive %.3f", g, p,
                 f1_score(y[te], pred["rf"][te], labels=CLASSES, average="macro", zero_division=0))
    labels = {"majority": "Majority class", "hr_only": "Heart rate only (logistic)",
              "logistic": "Logistic regression (all features)", "rf": f"Random Forest ({NAME})"}
    results = {labels[k]: scores(y, v) for k, v in pred.items()}
    per_drive = {g: f1_score(y[groups == g], pred["rf"][groups == g], labels=CLASSES, average="macro", zero_division=0)
                 for g in sorted(groups.unique())}
    for k, v in results.items():
        log.info("%-40s acc %.3f macro-F1 %.3f", k, v["accuracy"], v["macro_f1"])

    final_params = select(X, y, groups)
    model = rf(final_params).fit(X, y)
    out = model_dir(NAME)
    joblib.dump({"model": model, "features": list(X.columns), "classes": list(model.classes_), "name": NAME,
                 "raw_columns": RAW, "ratio_columns": RATIOS,
                 "baseline": "medians of raw_columns over the driver's own rest period (parked, start of journey)"},
                out / "model.joblib")
    cm = confusion_matrix(y, pred["rf"], labels=CLASSES)
    fig, ax = plt.subplots(figsize=(5, 4.5))
    ConfusionMatrixDisplay(cm, display_labels=CLASSES).plot(ax=ax, colorbar=False)
    ax.set_title(f"{NAME}\nleave-one-drive-out", fontsize=10)
    fig.tight_layout()
    fig.savefig(out / "figures" / "confusion_matrix_loro.png", dpi=150)
    plt.close(fig)
    plot_feature_importance(X.columns, model.feature_importances_, out / "figures" / "feature_importance.png", NAME)
    pd.DataFrame({"record": groups, "actual": y, **{f"pred_{k}": v for k, v in pred.items()}}).to_csv(
        out / "predictions_loro.csv", index=False)
    rf_res = results[labels["rf"]]
    save_json({"model_id": MODEL_ID, "model_name": NAME, "data": "REAL PhysioNet drivedb (9 drives, protocol labels)",
               "classes": CLASSES, "examples": int(len(X)), "class_counts": y.value_counts().to_dict(),
               "validation": "leave-one-record-out, nested hyperparameter selection", "test": rf_res,
               "comparison_same_folds": results, "per_drive_macro_f1": per_drive,
               "confusion_matrix": {"labels": CLASSES, "matrix": cm.tolist()},
               "params_per_fold": chosen, "final_params": final_params,
               "feature_importance": dict(zip(X.columns, map(float, model.feature_importances_)))}, out / "metrics.json")
    table = "| Model | Accuracy | Macro-F1 |\n|---|---|---|\n" + "\n".join(
        f"| {k} | {v['accuracy']:.3f} | {v['macro_f1']:.3f} |" for k, v in results.items())
    per_class = "| Level | Precision | Recall | F1 | Windows |\n|---|---|---|---|---|\n" + "\n".join(
        f"| {c} | {v['precision']:.3f} | {v['recall']:.3f} | {v['f1-score']:.3f} | {int(v['support'])} |"
        for c, v in rf_res["per_class"].items())
    report = json.loads((processed("driver_drivedb") / "labelling_report.json").read_text())
    write_model_card(
        out / "model_card.md", name=NAME, model_id=MODEL_ID, title="Driving-stress classifier from physiology (Random Forest)",
        purpose="Optional physiological stress signal for the CARA Driver Twin when a wearable provides heart rate, "
                "skin conductance, respiration and muscle activity. Informational: it is NOT an input to the Table II "
                "decision rules in this version.",
        data=f"PhysioNet drivedb, {groups.nunique()} real drives accepted by the protocol checks "
             f"({', '.join(report['accepted_records'])}); rejected: {', '.join(report['rejected_records'])} "
             "(reasons in labelling_report.json).",
        match="REAL physiological recordings during real driving (Boston, 1990s study). Labels are the study "
              "protocol's stress ratings of each drive period, not per-minute self-reports.",
        features=list(X.columns), target="`stress_level`: low (rest) / medium (highway) / high (city).",
        method=f"RandomForestClassifier, class_weight=balanced; grid `{GRID}`; final parameters `{final_params}`.",
        validation="Leave-one-record-out over the 9 drives with nested (inner leave-one-record-out) parameter "
                   "selection. The first rest of each drive is used only as the driver's baseline.",
        metrics_md="Leave-one-drive-out:\n\n" + table + "\n\nThis model per level:\n\n" + per_class
                   + "\n\nMacro-F1 per held-out drive: " + ", ".join(f"{k} {v:.2f}" for k, v in per_drive.items()),
        limitations=["Only 9 drives; results are indicative.",
                     "drivedb does not identify drivers; repeated drivers would make results optimistic.",
                     "Period-level labels: stress is assumed constant within a city / highway / rest period.",
                     "Needs a skin-conductance sensor, which typical cars and many wearables do not have.",
                     "Not a medical or psychological diagnosis."],
        files=["model.joblib", "metrics.json", "predictions_loro.csv", "figures/confusion_matrix_loro.png",
               "figures/feature_importance.png"],
    )
    log.info("saved %s", out)


if __name__ == "__main__":
    main()
