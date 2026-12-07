"""Train M13 cara_veh_machine_failure_clf_<algo>_v1: failure classifier on AI4I 2020 (PROXY, rare-event example).

Why: CARA's vehicle twin turns component condition into risk. No open passenger-car dataset labels component
failures, so AI4I 2020 (a published, SYNTHETIC milling-machine dataset, CC BY 4.0) is used to demonstrate and
evaluate the rare-failure classification method: imbalance handling, precision-recall evaluation, feature importance.
It is NOT a car model and is not loaded by the CARA twins.

Inputs    : product quality (L/M/H), air and process temperature, rotational speed, torque, tool wear, plus two
            physically motivated features (mechanical power = torque x angular speed, temperature difference).
            The five failure-MODE columns are excluded: they are the failure itself (target leakage).
Target    : machine_failure (3.4 % positive).
Split     : stratified 80 / 20; algorithm (Random Forest vs XGBoost) and hyperparameters chosen by 5-fold stratified
            CV on the training part using average precision (area under the precision-recall curve).
Baselines : always "no failure"; logistic regression on the same features.

Run from the repository root:  python ml/training/vehicle/train_machine_failure_classifier.py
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
from sklearn.metrics import (PrecisionRecallDisplay, average_precision_score, f1_score, precision_score,  # noqa: E402
                             recall_score, roc_auc_score)
from sklearn.model_selection import StratifiedKFold, train_test_split  # noqa: E402
from sklearn.pipeline import make_pipeline  # noqa: E402
from sklearn.preprocessing import StandardScaler  # noqa: E402
from xgboost import XGBClassifier  # noqa: E402

from common_training import SEED, get_logger, model_dir, plot_feature_importance, processed, save_json, set_seed, \
    write_model_card  # noqa: E402

log = get_logger("machine_failure")
MODEL_ID = "M13"
GRIDS = {
    "rf": {"n_estimators": [400], "max_depth": [None, 12], "min_samples_leaf": [1, 3], "max_features": ["sqrt", 0.5]},
    "xgb": {"n_estimators": [400], "max_depth": [3, 5], "learning_rate": [0.05, 0.1], "subsample": [0.8],
            "colsample_bytree": [0.8]},
}
LEAKY = ["failure_tool_wear", "failure_heat_dissipation", "failure_power", "failure_overstrain", "failure_random",
         "failure_without_mode", "mode_without_failure"]


def features(df: pd.DataFrame) -> pd.DataFrame:
    X = pd.DataFrame({
        "quality_L": (df["product_quality"] == "L").astype(int), "quality_M": (df["product_quality"] == "M").astype(int),
        "quality_H": (df["product_quality"] == "H").astype(int),
        "air_temperature_k": df["air_temperature_k"], "process_temperature_k": df["process_temperature_k"],
        "rotational_speed_rpm": df["rotational_speed_rpm"], "torque_nm": df["torque_nm"],
        "tool_wear_min": df["tool_wear_min"], "power_w": df["torque_nm"] * df["rotational_speed_rpm"] * 2 * np.pi / 60,
        "temperature_difference_k": df["process_temperature_k"] - df["air_temperature_k"],
    })
    assert not set(LEAKY) & set(X.columns)
    return X


def make(algo: str, p: dict, pos_weight: float):
    if algo == "rf":
        return RandomForestClassifier(random_state=SEED, n_jobs=-1, class_weight="balanced_subsample", **p)
    return XGBClassifier(random_state=SEED, n_jobs=-1, eval_metric="aucpr", scale_pos_weight=pos_weight, **p)


def binary(y, prob, thr) -> dict:
    p = (prob >= thr).astype(int)
    return {"average_precision": average_precision_score(y, prob), "roc_auc": roc_auc_score(y, prob),
            "threshold": thr, "precision": precision_score(y, p, zero_division=0), "recall": recall_score(y, p),
            "f1": f1_score(y, p)}


def main() -> None:
    set_seed()
    df = pd.read_csv(processed("machine_ai4i", "ai4i_clean.csv"))
    X, y = features(df), df["machine_failure"].astype(int)
    Xtr, Xte, ytr, yte = train_test_split(X, y, test_size=0.2, stratify=y, random_state=SEED)
    pos_weight = float((ytr == 0).sum() / (ytr == 1).sum())
    cv = StratifiedKFold(n_splits=5, shuffle=True, random_state=SEED)

    tuning, best = [], None
    for algo, grid in GRIDS.items():
        for vals in product(*grid.values()):
            p = dict(zip(grid, vals))
            oof = np.zeros(len(ytr))
            for a, b in cv.split(Xtr, ytr):
                oof[b] = make(algo, p, pos_weight).fit(Xtr.iloc[a], ytr.iloc[a]).predict_proba(Xtr.iloc[b])[:, 1]
            ap = average_precision_score(ytr, oof)
            tuning.append({"algo": algo, "params": p, "cv_average_precision": ap})
            if best is None or ap > best[2]:
                best = (algo, p, ap, oof)
    algo, params, cv_ap, oof = best
    # Decision threshold for the reported F1 / precision / recall: maximise F1 on OUT-OF-FOLD training predictions
    grid_t = np.round(np.arange(0.05, 0.96, 0.01), 2)
    thr = float(grid_t[int(np.argmax([f1_score(ytr, (oof >= t).astype(int)) for t in grid_t]))])
    name = f"cara_veh_machine_failure_clf_{algo}_v1"
    log.info("selected %s %s (CV average precision %.3f), threshold %.2f", algo, params, cv_ap, thr)

    model = make(algo, params, pos_weight).fit(Xtr, ytr)
    prob = model.predict_proba(Xte)[:, 1]
    lr = make_pipeline(StandardScaler(), LogisticRegression(max_iter=3000, class_weight="balanced")).fit(Xtr, ytr)
    lr_oof = np.zeros(len(ytr))
    for a, b in cv.split(Xtr, ytr):
        lr_oof[b] = make_pipeline(StandardScaler(), LogisticRegression(max_iter=3000, class_weight="balanced")) \
            .fit(Xtr.iloc[a], ytr.iloc[a]).predict_proba(Xtr.iloc[b])[:, 1]
    lr_thr = float(grid_t[int(np.argmax([f1_score(ytr, (lr_oof >= t).astype(int)) for t in grid_t]))])
    results = {
        "Always 'no failure'": {"average_precision": float(yte.mean()), "roc_auc": 0.5, "threshold": None,
                                "precision": 0.0, "recall": 0.0, "f1": 0.0},
        "Logistic regression": binary(yte, lr.predict_proba(Xte)[:, 1], lr_thr),
        f"{'Random Forest' if algo == 'rf' else 'XGBoost'} ({name})": binary(yte, prob, thr),
    }
    for k, v in results.items():
        log.info("%-50s AP %.3f ROC-AUC %.3f F1 %.3f recall %.3f precision %.3f", k, v["average_precision"],
                 v["roc_auc"], v["f1"], v["recall"], v["precision"])

    out = model_dir(name)
    joblib.dump({"model": model, "features": list(X.columns), "threshold": thr, "name": name}, out / "model.joblib")
    pd.DataFrame({"actual": yte.to_numpy(), "probability": prob}).to_csv(out / "predictions_test.csv", index=False)
    fig, ax = plt.subplots(figsize=(5, 4.5))
    PrecisionRecallDisplay.from_predictions(yte, prob, ax=ax, name=name)
    ax.set_title(f"{name}\nheld-out test set (AI4I, proxy)", fontsize=9)
    fig.tight_layout()
    fig.savefig(out / "figures" / "precision_recall_test.png", dpi=150)
    plt.close(fig)
    imp = model.feature_importances_
    plot_feature_importance(X.columns, imp, out / "figures" / "feature_importance.png", name)
    this = results[list(results)[-1]]
    save_json({"model_id": MODEL_ID, "model_name": name, "data": "AI4I 2020 (PROXY; synthetic milling machine)",
               "target": "machine_failure", "positive_rate": float(y.mean()), "test": this,
               "comparison_same_test_set": results, "tuning": {"cv": "5-fold stratified, average precision",
               "grid": tuning, "selected": {"algo": algo, "params": params, "cv_average_precision": cv_ap}},
               "threshold_selection": "max F1 on out-of-fold training predictions",
               "feature_importance": dict(zip(X.columns, map(float, imp)))}, out / "metrics.json")
    table = "| Model | Avg. precision | ROC-AUC | Precision | Recall | F1 |\n|---|---|---|---|---|---|\n" + "\n".join(
        f"| {k} | {v['average_precision']:.3f} | {v['roc_auc']:.3f} | {v['precision']:.3f} | {v['recall']:.3f} | {v['f1']:.3f} |"
        for k, v in results.items())
    write_model_card(
        out / "model_card.md", name=name, model_id=MODEL_ID, title="Rare-failure classifier (AI4I 2020, proxy)",
        purpose="Demonstrate and evaluate CARA's failure-risk classification method on a public labelled failure "
                "dataset. Not loaded by the CARA twins.",
        data=f"AI4I 2020 Predictive Maintenance Dataset, {len(df):,} rows, {int(y.sum())} failures.",
        match="PROXY: synthetic milling-machine data (published as synthetic by its authors), NOT vehicle data.",
        features=list(X.columns), target="`machine_failure` (0 / 1).",
        method=f"{'RandomForestClassifier (class_weight=balanced_subsample)' if algo == 'rf' else 'XGBClassifier (scale_pos_weight)'}; "
               f"algorithm and parameters `{params}` chosen over RF and XGBoost grids by 5-fold CV average precision "
               f"({cv_ap:.3f}); decision threshold {thr:.2f} from out-of-fold predictions.",
        validation="Stratified 80 / 20 split; test set used once. Failure-mode columns excluded (leakage).",
        metrics_md="Held-out test set (2,000 rows):\n\n" + table,
        limitations=["Synthetic machine data; the numbers do not transfer to vehicles.",
                     "Failure rules in AI4I are deterministic functions of the inputs, which makes the task easier "
                     "than real failure prediction."],
        files=["model.joblib", "metrics.json", "predictions_test.csv", "figures/precision_recall_test.png",
               "figures/feature_importance.png"],
    )
    log.info("saved %s", out)


if __name__ == "__main__":
    main()
