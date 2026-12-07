"""Train M01 cara_veh_battery_soh_rf_v1 and M02 cara_veh_battery_soh_xgb_v1 (battery State of Health regression).

Data      : NASA Randomized Battery Usage 2 (real), 4 cells, leakage-free features (see battery_features.py)
Validation: leave-one-cell-out (LOCO) cross-validation: each cell is predicted by a model that never saw it.
            Hyperparameters are tuned by an INNER leave-one-cell-out over the 3 training cells only (nested CV),
            so the held-out cell never influences model selection.
Ablation  : USAGE_FEATURES (prognosis from usage) vs OPERATION_FEATURES (estimation from normal-use behaviour).
Baselines : training-mean predictor; linear regression on the same features.
Final     : the deployed model is refit on all 4 cells with the hyperparameters most often selected in the outer folds.

Run from the repository root:  python ml/training/battery/train_battery_soh_tree_models.py
"""

from __future__ import annotations

import sys
from collections import Counter
from itertools import product
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import joblib  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from sklearn.ensemble import RandomForestRegressor  # noqa: E402
from sklearn.linear_model import LinearRegression  # noqa: E402
from sklearn.pipeline import make_pipeline  # noqa: E402
from sklearn.preprocessing import StandardScaler  # noqa: E402
from xgboost import XGBRegressor  # noqa: E402

from battery_features import OPERATION_FEATURES, TARGET, USAGE_FEATURES, build_battery_table  # noqa: E402
from common_training import (SEED, get_logger, metrics_table, model_dir, plot_actual_vs_predicted,  # noqa: E402
                             plot_feature_importance, regression_metrics, save_json, set_seed, write_model_card)

log = get_logger("battery_tree")
FEATURE_SETS = {"usage": USAGE_FEATURES, "operation": OPERATION_FEATURES}
GRIDS = {
    "rf": {"n_estimators": [300], "max_depth": [None, 6], "min_samples_leaf": [1, 3], "max_features": [1.0, 0.5]},
    "xgb": {"n_estimators": [300], "max_depth": [2, 4], "learning_rate": [0.03, 0.1], "subsample": [0.8],
            "min_child_weight": [1, 3]},
}
NAMES = {"rf": ("M01", "cara_veh_battery_soh_rf_v1", "Random Forest"),
         "xgb": ("M02", "cara_veh_battery_soh_xgb_v1", "XGBoost")}


def make(algo: str, params: dict):
    if algo == "rf":
        return RandomForestRegressor(random_state=SEED, n_jobs=-1, **params)
    if algo == "xgb":
        return XGBRegressor(random_state=SEED, n_jobs=8, objective="reg:squarederror", **params)
    if algo == "linear":
        return make_pipeline(StandardScaler(), LinearRegression())
    raise ValueError(algo)


def grid(algo: str):
    g = GRIDS[algo]
    return [dict(zip(g, v)) for v in product(*g.values())]


def inner_select(algo: str, df: pd.DataFrame, feats: list[str]) -> dict:
    """Pick hyperparameters by leave-one-cell-out over the training cells only."""
    best, best_rmse = None, np.inf
    for params in grid(algo):
        errs = []
        for cell in df["cell"].unique():
            tr, va = df[df["cell"] != cell], df[df["cell"] == cell]
            m = make(algo, params).fit(tr[feats], tr[TARGET])
            errs.append((m.predict(va[feats]) - va[TARGET]) ** 2)
        rmse = float(np.sqrt(np.concatenate(errs).mean()))
        if rmse < best_rmse:
            best, best_rmse = params, rmse
    return best


def loco(algo: str, df: pd.DataFrame, feats: list[str]) -> tuple[pd.DataFrame, list[dict]]:
    preds, chosen = [], []
    for cell in sorted(df["cell"].unique()):
        tr, te = df[df["cell"] != cell], df[df["cell"] == cell]
        if algo == "mean":
            p = np.full(len(te), tr[TARGET].mean())
        else:
            params = inner_select(algo, tr, feats) if algo in GRIDS else {}
            chosen.append(params)
            p = make(algo, params).fit(tr[feats], tr[TARGET]).predict(te[feats])
        preds.append(te[["cell", "reference_index", TARGET]].assign(predicted=p))
    return pd.concat(preds, ignore_index=True), chosen


def summarise(pred: pd.DataFrame) -> dict:
    return {"overall": regression_metrics(pred[TARGET], pred["predicted"]),
            "per_cell": {c: regression_metrics(g[TARGET], g["predicted"]) for c, g in pred.groupby("cell")}}


def main() -> None:
    set_seed()
    df = build_battery_table()
    df = df[df["has_operation_window"] | df[OPERATION_FEATURES].notna().all(axis=1)]
    df = df.dropna(subset=OPERATION_FEATURES).reset_index(drop=True)
    log.info("battery table: %d checks from %d cells", len(df), df["cell"].nunique())

    results, preds_all, chosen_all = {}, {}, {}
    for fs_name, feats in FEATURE_SETS.items():
        for algo in ("mean", "linear", "rf", "xgb"):
            pred, chosen = loco(algo, df, feats)
            key = f"{algo}|{fs_name}"
            results[key], preds_all[key], chosen_all[key] = summarise(pred), pred, chosen
            log.info("%-18s LOCO RMSE %.3f  MAE %.3f  R2 %.3f", key, *(results[key]["overall"][k] for k in ("rmse", "mae", "r2")))

    for algo in ("rf", "xgb"):
        model_id, name, label = NAMES[algo]
        out = model_dir(name)
        feats = OPERATION_FEATURES
        votes = Counter(tuple(sorted(p.items())) for p in chosen_all[f"{algo}|operation"])
        final_params = dict(votes.most_common(1)[0][0])
        final = make(algo, final_params).fit(df[feats], df[TARGET])
        joblib.dump({"model": final, "features": feats, "target": TARGET, "name": name}, out / "model.joblib")

        pred = preds_all[f"{algo}|operation"]
        pred.to_csv(out / "predictions.csv", index=False)
        plot_actual_vs_predicted(pred[TARGET], pred["predicted"], out / "figures" / "actual_vs_predicted_loco.png",
                                 f"{name}\nleave-one-cell-out SOH", "SOH %", groups=pred["cell"])
        imp = final.feature_importances_
        plot_feature_importance(feats, imp, out / "figures" / "feature_importance.png", f"{name} feature importance")

        table_rows = {f"{a} ({fs})": results[f"{a}|{fs}"]["overall"] for fs in FEATURE_SETS for a in ("mean", "linear", "rf", "xgb")}
        metrics = {
            "model_id": model_id, "model_name": name, "task": "battery SOH regression (%)",
            "validation": "leave-one-cell-out, nested hyperparameter selection",
            "primary_feature_set": "operation",
            "this_model_loco": results[f"{algo}|operation"],
            "ablation_and_baselines": {k: v["overall"] for k, v in results.items()},
            "per_cell_all_models": {k: v["per_cell"] for k, v in results.items()},
            "hyperparameters_selected_per_fold": chosen_all[f"{algo}|operation"],
            "final_hyperparameters": final_params, "final_training_rows": len(df),
            "feature_importance": dict(zip(feats, map(float, imp))),
        }
        save_json(metrics, out / "metrics.json")
        write_model_card(
            out / "model_card.md", name=name, model_id=model_id, title=f"Battery State of Health regressor ({label})",
            purpose="Estimate the battery State of Health (SOH, %) for the CARA Vehicle Digital Twin from statistics "
                    "of normal charge / discharge operation, without a dedicated capacity test.",
            data="NASA PCoE Randomized Battery Usage 2 (Room Temperature Random Walk): 4 Li-ion 18650 cells "
                 f"(RW3-RW6), {len(df)} capacity checks with a preceding normal-use window.",
            match="REAL laboratory data (direct match for battery degradation; small cells, not an automotive pack).",
            features=feats, target="`soh_pct` = measured reference capacity / first measured capacity of the cell x 100.",
            method=f"{label} regressor. Hyperparameter grid: `{GRIDS[algo]}`. Final hyperparameters: `{final_params}` "
                   "(most frequently selected across outer folds), refit on all cells.",
            validation="Leave-one-cell-out: 4 folds, each predicting an unseen cell. Inner leave-one-cell-out on the 3 "
                       "training cells selects hyperparameters (nested CV). Features measured during the reference "
                       "test itself are excluded to avoid label leakage.",
            metrics_md="Leave-one-cell-out results (SOH percentage points):\n\n" + metrics_table(table_rows)
                       + "\n\n`usage` = usage features only (prognosis); `operation` = usage + normal-use behaviour "
                         "(estimation, this model).",
            limitations=["Only 4 cells and 138 labelled checks: metrics have wide uncertainty.",
                         "Laboratory cells at room temperature under one random-walk protocol; not an EV pack.",
                         "SOH is relative to the first measured capacity because NASA gives no rated capacity.",
                         "Charge-based features assume a full recharge after each random-walk discharge."],
            files=["model.joblib", "metrics.json", "predictions.csv", "figures/actual_vs_predicted_loco.png",
                   "figures/feature_importance.png"],
        )
        log.info("saved %s", out)


if __name__ == "__main__":
    main()
