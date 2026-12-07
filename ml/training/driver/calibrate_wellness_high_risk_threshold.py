"""Choose the high-risk decision threshold for M11 cara_drv_wellness_rf_v1 (deterministic rule, not a new model).

Problem: with arg-max prediction M11 recalls only 32 % of high_risk sessions (see its model card). For a safety
advisory, missing a high-risk driver is worse than a false alarm, so the Driver Twin applies a rule:

    if P(high_risk) >= tau: class = high_risk     else: class = arg-max class

How tau is chosen (no test-set peeking):
  1. Same 80 / 20 stratified split and seed as training; the TEST part is not touched in steps 2-3.
  2. Out-of-fold P(high_risk) on the TRAINING part: 5-fold stratified CV with M11's selected hyperparameters.
  3. tau = the LARGEST threshold whose out-of-fold high_risk recall >= TARGET_RECALL (largest = fewest false alarms).
  4. The rule is then evaluated ONCE on the held-out test set with the saved M11 model, and both the arg-max and the
     thresholded results are reported.

Output: ml/models/cara_drv_wellness_rf_v1/decision_threshold.json (read by the CARA Driver Twin).

Run from the repository root:  python ml/training/driver/calibrate_wellness_high_risk_threshold.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import joblib  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from sklearn.ensemble import RandomForestClassifier  # noqa: E402
from sklearn.metrics import confusion_matrix, precision_score, recall_score  # noqa: E402
from sklearn.model_selection import StratifiedKFold, train_test_split  # noqa: E402

from common_training import SEED, get_logger, model_dir, processed, save_json, set_seed  # noqa: E402
from train_driver_wellness_rf import CLASSES, NAME, features, scores  # noqa: E402

log = get_logger("wellness_threshold")
TARGET_RECALL = 0.80
GRID = np.round(np.arange(0.05, 0.951, 0.01), 2)


def apply_rule(proba: np.ndarray, classes: list[str], tau: float) -> np.ndarray:
    hr = classes.index("high_risk")
    pred = np.array(classes)[proba.argmax(axis=1)]
    return np.where(proba[:, hr] >= tau, "high_risk", pred)


def main() -> None:
    set_seed()
    df = pd.read_csv(processed("synthetic_driver_wellness", "driver_wellness_sessions.csv"))
    X, y = features(df), df["wellness_class"]
    Xtr, Xte, ytr, yte = train_test_split(X, y, test_size=0.2, stratify=y, random_state=SEED)
    out = model_dir(NAME)
    params = json.loads((out / "metrics.json").read_text())["tuning"]["selected"]

    oof = np.zeros((len(Xtr), 4))
    classes = None
    for a, b in StratifiedKFold(n_splits=5, shuffle=True, random_state=SEED).split(Xtr, ytr):
        rf = RandomForestClassifier(random_state=SEED, n_jobs=-1, class_weight="balanced_subsample", **params)
        rf.fit(Xtr.iloc[a], ytr.iloc[a])
        classes = list(rf.classes_)
        oof[b] = rf.predict_proba(Xtr.iloc[b])
    hr = classes.index("high_risk")
    is_hr = (ytr.to_numpy() == "high_risk")

    curve = []
    for t in GRID:
        flag = oof[:, hr] >= t
        curve.append({"tau": float(t), "oof_recall": float(flag[is_hr].mean()),
                      "oof_precision": float(is_hr[flag].mean()) if flag.any() else 0.0,
                      "flagged_share": float(flag.mean())})
    eligible = [c for c in curve if c["oof_recall"] >= TARGET_RECALL]
    chosen = max(eligible, key=lambda c: c["tau"])
    tau = chosen["tau"]
    log.info("chosen tau %.2f: out-of-fold high_risk recall %.3f, precision %.3f", tau, chosen["oof_recall"],
             chosen["oof_precision"])

    bundle = joblib.load(out / "model.joblib")
    proba_te = bundle["model"].predict_proba(Xte)
    argmax_pred = apply_rule(proba_te, bundle["classes"], 1.01)
    rule_pred = apply_rule(proba_te, bundle["classes"], tau)
    res = {}
    for label, p in (("argmax", argmax_pred), ("threshold_rule", rule_pred)):
        s = scores(yte, p)
        res[label] = {"accuracy": s["accuracy"], "macro_f1": s["macro_f1"],
                      "high_risk_recall": float(recall_score(yte, p, labels=["high_risk"], average="micro")),
                      "high_risk_precision": float(precision_score(yte, p, labels=["high_risk"], average="micro",
                                                                   zero_division=0)),
                      "high_risk_predicted_normal": int(((yte == "high_risk") & (p == "normal")).sum()),
                      "confusion_matrix": confusion_matrix(yte, p, labels=CLASSES).tolist()}
        log.info("TEST %-15s acc %.3f macro-F1 %.3f high_risk recall %.3f precision %.3f", label, s["accuracy"],
                 s["macro_f1"], res[label]["high_risk_recall"], res[label]["high_risk_precision"])

    save_json({"model_name": NAME, "rule": "if P(high_risk) >= tau then high_risk else arg-max class",
               "tau": tau, "target_oof_recall": TARGET_RECALL,
               "selection": "largest tau with out-of-fold (5-fold, training part only) high_risk recall >= target",
               "oof_at_tau": chosen, "oof_curve": curve, "test_once": res, "labels": CLASSES,
               "data": "SYNTHETIC cara_synth_driver_wellness_v1 (simulation-based result)"},
              out / "decision_threshold.json")
    log.info("saved %s", out / "decision_threshold.json")


if __name__ == "__main__":
    main()
