"""Train M11 cara_drv_wellness_rf_v1: driver wellness classifier (Random Forest, as specified for CARA).

Data      : SYNTHETIC cara_synth_driver_wellness_v1 (hidden-truth simulation; real VED driving behaviour and real
            drivedb heart-rate base). Hidden variables are never model inputs.
Classes   : normal | stressed_agitated (-> Slow Down) | fatigued (-> Take Rest) | high_risk
Split     : stratified 80 / 20 train / test; hyperparameters by 5-fold stratified CV on the training part (macro-F1).
Imbalance : class_weight = "balanced_subsample"; macro-F1 is the primary metric so rare, safety-relevant classes count.
Baselines : majority class; the mood-only rule the frontend prototype uses (Tired -> fatigued, Angry / Stressed ->
            stressed_agitated, else normal); multinomial logistic regression on the same features.
Outputs   : accuracy, macro and per-class precision / recall / F1, confusion matrix, class distribution.
            Not a medical or psychological diagnosis.

Run from the repository root:  python ml/training/driver/train_driver_wellness_rf.py
"""

from __future__ import annotations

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
from sklearn.metrics import (accuracy_score, classification_report, confusion_matrix,  # noqa: E402
                             ConfusionMatrixDisplay, f1_score)
from sklearn.model_selection import StratifiedKFold, train_test_split  # noqa: E402
from sklearn.pipeline import make_pipeline  # noqa: E402
from sklearn.preprocessing import StandardScaler  # noqa: E402

from common_training import (SEED, get_logger, model_dir, plot_feature_importance, processed, save_json,  # noqa: E402
                             set_seed, write_model_card)

log = get_logger("driver_wellness")
NAME, MODEL_ID = "cara_drv_wellness_rf_v1", "M11"
CLASSES = ["normal", "stressed_agitated", "fatigued", "high_risk"]
MOODS = ["Normal", "Happy", "Tired", "Angry", "Stressed"]
GRID = {"n_estimators": [400], "max_depth": [None, 14], "min_samples_leaf": [1, 5], "max_features": ["sqrt", 0.5]}


def features(df: pd.DataFrame) -> pd.DataFrame:
    """Model inputs. Optional inputs (sleep, heart rate) get a 'provided' flag and a neutral fill value."""
    X = pd.DataFrame(index=df.index)
    for m in MOODS:
        X[f"mood_{m.lower()}"] = (df["reported_mood"] == m).astype(int)
    X["reported_fatigue"] = df["reported_fatigue"]
    X["sleep_provided"] = df["sleep_hours_reported"].notna().astype(int)
    X["sleep_hours"] = df["sleep_hours_reported"].fillna(7.0)
    X["hour_sin"] = np.sin(2 * np.pi * df["hour_of_day"] / 24)
    X["hour_cos"] = np.cos(2 * np.pi * df["hour_of_day"] / 24)
    X["continuous_driving_min"] = df["continuous_driving_min"]
    for c in ("harsh_brakes_per_100km", "harsh_accels_per_100km", "speed_std_kmh", "stops_per_km"):
        X[c] = df[c]
    X["hr_provided"] = df["heart_rate_bpm"].notna().astype(int)
    X["heart_rate_bpm"] = df["heart_rate_bpm"].fillna(df["heart_rate_bpm"].median())
    return X


def mood_rule(df: pd.DataFrame) -> np.ndarray:
    return np.select([df["reported_mood"] == "Tired", df["reported_mood"].isin(["Angry", "Stressed"])],
                     ["fatigued", "stressed_agitated"], "normal")


def scores(y, p) -> dict:
    rep = classification_report(y, p, labels=CLASSES, output_dict=True, zero_division=0)
    return {"accuracy": accuracy_score(y, p), "macro_f1": f1_score(y, p, labels=CLASSES, average="macro", zero_division=0),
            "macro_precision": rep["macro avg"]["precision"], "macro_recall": rep["macro avg"]["recall"],
            "per_class": {c: {k: rep[c][k] for k in ("precision", "recall", "f1-score", "support")} for c in CLASSES}}


def main() -> None:
    set_seed()
    df = pd.read_csv(processed("synthetic_driver_wellness", "driver_wellness_sessions.csv"))
    X, y = features(df), df["wellness_class"]
    Xtr, Xte, ytr, yte, dtr, dte = train_test_split(X, y, df, test_size=0.2, stratify=y, random_state=SEED)

    cv = StratifiedKFold(n_splits=5, shuffle=True, random_state=SEED)
    best, best_f1, tune_rows = None, -1, []
    for vals in product(*GRID.values()):
        p = dict(zip(GRID, vals))
        f1s = [f1_score(ytr.iloc[b], RandomForestClassifier(random_state=SEED, n_jobs=-1, class_weight="balanced_subsample", **p)
                        .fit(Xtr.iloc[a], ytr.iloc[a]).predict(Xtr.iloc[b]), average="macro") for a, b in cv.split(Xtr, ytr)]
        tune_rows.append({"params": p, "cv_macro_f1": float(np.mean(f1s)), "cv_macro_f1_sd": float(np.std(f1s))})
        log.info("%s cv macro-F1 %.4f", p, tune_rows[-1]["cv_macro_f1"])
        if tune_rows[-1]["cv_macro_f1"] > best_f1:
            best, best_f1 = p, tune_rows[-1]["cv_macro_f1"]

    rf = RandomForestClassifier(random_state=SEED, n_jobs=-1, class_weight="balanced_subsample", **best).fit(Xtr, ytr)
    pred = rf.predict(Xte)
    lr = make_pipeline(StandardScaler(), LogisticRegression(max_iter=3000, class_weight="balanced")).fit(Xtr, ytr)
    results = {
        "Majority-class baseline": scores(yte, np.full(len(yte), ytr.mode()[0])),
        "Mood-only rule (frontend prototype)": scores(yte, mood_rule(dte)),
        "Logistic regression": scores(yte, lr.predict(Xte)),
        f"Random Forest ({NAME})": scores(yte, pred),
    }
    for k, v in results.items():
        log.info("%-40s acc %.3f macro-F1 %.3f", k, v["accuracy"], v["macro_f1"])

    out = model_dir(NAME)
    joblib.dump({"model": rf, "features": list(X.columns), "classes": list(rf.classes_), "name": NAME,
                 "fill_values": {"sleep_hours": 7.0, "heart_rate_bpm": float(df["heart_rate_bpm"].median())}},
                out / "model.joblib")
    proba = rf.predict_proba(Xte)
    pd.DataFrame({"session_id": dte["session_id"], "actual": yte, "predicted": pred,
                  **{f"p_{c}": proba[:, i] for i, c in enumerate(rf.classes_)}}).to_csv(out / "predictions_test.csv", index=False)
    cm = confusion_matrix(yte, pred, labels=CLASSES)
    fig, ax = plt.subplots(figsize=(6, 5))
    ConfusionMatrixDisplay(cm, display_labels=CLASSES).plot(ax=ax, colorbar=False, xticks_rotation=30)
    ax.set_title(f"{NAME}\nheld-out test set (synthetic)", fontsize=10)
    fig.tight_layout()
    fig.savefig(out / "figures" / "confusion_matrix_test.png", dpi=150)
    plt.close(fig)
    plot_feature_importance(X.columns, rf.feature_importances_, out / "figures" / "feature_importance.png", NAME)

    save_json({"model_id": MODEL_ID, "model_name": NAME, "data": "SYNTHETIC cara_synth_driver_wellness_v1",
               "classes": CLASSES, "class_distribution_all": y.value_counts().to_dict(),
               "class_distribution_test": yte.value_counts().to_dict(), "test": results[f"Random Forest ({NAME})"],
               "comparison_same_test_set": results, "confusion_matrix_test": {"labels": CLASSES, "matrix": cm.tolist()},
               "tuning": {"cv": "5-fold stratified, macro-F1", "grid": tune_rows, "selected": best},
               "feature_importance": dict(zip(X.columns, map(float, rf.feature_importances_)))}, out / "metrics.json")
    table = "| Model | Accuracy | Macro precision | Macro recall | Macro F1 |\n|---|---|---|---|---|\n" + "\n".join(
        f"| {k} | {v['accuracy']:.3f} | {v['macro_precision']:.3f} | {v['macro_recall']:.3f} | {v['macro_f1']:.3f} |"
        for k, v in results.items())
    pc = results[f"Random Forest ({NAME})"]["per_class"]
    per_class = "| Class | Precision | Recall | F1 | Test support |\n|---|---|---|---|---|\n" + "\n".join(
        f"| {c} | {v['precision']:.3f} | {v['recall']:.3f} | {v['f1-score']:.3f} | {int(v['support'])} |" for c, v in pc.items())
    write_model_card(
        out / "model_card.md", name=NAME, model_id=MODEL_ID, title="Driver wellness classifier (Random Forest)",
        purpose="Classify the driver's current wellness for the CARA Driver Digital Twin from the mood and fatigue the "
                "driver reports, sleep, time of day, time driving, driving behaviour and optional heart rate. Feeds the "
                "decision engine (fatigued -> Take Rest, stressed_agitated -> Slow Down, high_risk -> highest priority).",
        data=f"cara_synth_driver_wellness_v1: {len(df):,} simulated driving sessions (hidden-truth design).",
        match="SYNTHETIC labels from documented simulation assumptions; driving behaviour (VED) and heart-rate base "
              "(PhysioNet drivedb) are REAL. Report results as simulation-based. Not a medical or psychological diagnosis.",
        features=list(X.columns), target="`wellness_class`: normal / stressed_agitated / fatigued / high_risk.",
        method=f"RandomForestClassifier, class_weight=balanced_subsample. Grid `{GRID}`; selected `{best}` "
               "by 5-fold stratified CV (macro-F1).",
        validation="Stratified 80 / 20 split; the test set is used once for the final evaluation.",
        metrics_md="Held-out test set:\n\n" + table + "\n\nThis model per class:\n\n" + per_class
                   + "\n\nConfusion matrix: `figures/confusion_matrix_test.png`.",
        limitations=["Labels come from a simulator with assumed effect sizes and thresholds.",
                     "Self-reported mood and fatigue are manual inputs; no camera-based detection is implemented.",
                     "Needs validation with real, consented driver studies before any real-world use."],
        files=["model.joblib", "metrics.json", "predictions_test.csv", "figures/confusion_matrix_test.png",
               "figures/feature_importance.png"],
    )
    log.info("saved %s", out)


if __name__ == "__main__":
    main()
