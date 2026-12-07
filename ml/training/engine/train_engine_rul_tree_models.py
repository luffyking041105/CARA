"""Train M04 cara_veh_engine_rul_rf_v1 and M05 cara_veh_engine_rul_xgb_v1 (engine remaining useful life).

PROXY DATA: NASA C-MAPSS simulated turbofan engines. Used to develop and benchmark the RF / XGBoost health-regression
pipeline with genuine degradation labels; results are not passenger-car engine results.

Data      : all four subsets (FD001-FD004) in one model, regime-normalised (see engine_features.py).
Target    : rul_capped = min(RUL, 125) cycles. CARA health_pct = rul_capped / 125 x 100 (derived).
Tuning    : 3-fold GroupKFold by engine on the training set (an engine never appears in two folds).
Test      : NASA's official test set, last cycle of each of the 707 test engines (never used for training or tuning).
Metrics   : RMSE, MAE, R² and the PHM08 asymmetric score, overall and per subset; baselines: training-mean and
            linear regression on the same features.

Run from the repository root:  python ml/training/engine/train_engine_rul_tree_models.py
"""

from __future__ import annotations

import sys
from itertools import product
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import joblib  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from sklearn.ensemble import RandomForestRegressor  # noqa: E402
from sklearn.linear_model import Ridge  # noqa: E402
from sklearn.model_selection import GroupKFold  # noqa: E402
from sklearn.pipeline import make_pipeline  # noqa: E402
from sklearn.preprocessing import StandardScaler  # noqa: E402
from xgboost import XGBRegressor  # noqa: E402

from common_training import (SEED, cmapss_score, get_logger, metrics_table, model_dir,  # noqa: E402
                             plot_actual_vs_predicted, plot_feature_importance, regression_metrics, save_json,
                             set_seed, write_model_card)
from engine_features import RegimeNormaliser, SENSORS, TARGET, WINDOW, load, tree_features  # noqa: E402,F401

log = get_logger("engine_tree")
GRIDS = {
    "rf": {"n_estimators": [300], "max_depth": [12, 20], "min_samples_leaf": [5, 20], "max_features": [0.33],
           "max_samples": [0.3]},
    "xgb": {"n_estimators": [600], "max_depth": [4, 6], "learning_rate": [0.05], "subsample": [0.8],
            "colsample_bytree": [0.7], "min_child_weight": [5, 20]},
}
NAMES = {"rf": ("M04", "cara_veh_engine_rul_rf_v1", "Random Forest"),
         "xgb": ("M05", "cara_veh_engine_rul_xgb_v1", "XGBoost")}


def make(algo: str, p: dict):
    if algo == "rf":
        return RandomForestRegressor(random_state=SEED, n_jobs=-1, **p)
    if algo == "xgb":
        return XGBRegressor(random_state=SEED, n_jobs=-1, tree_method="hist", **p)
    return make_pipeline(StandardScaler(), Ridge(alpha=1.0))


def tune(algo: str, X: pd.DataFrame, y: pd.Series, groups: pd.Series) -> tuple[dict, list]:
    log_rows, best, best_rmse = [], None, np.inf
    for vals in product(*GRIDS[algo].values()):
        p = dict(zip(GRIDS[algo], vals))
        errs = []
        for tr, va in GroupKFold(n_splits=3).split(X, y, groups):
            m = make(algo, p).fit(X.iloc[tr], y.iloc[tr])
            errs.append(np.sqrt(np.mean((m.predict(X.iloc[va]) - y.iloc[va]) ** 2)))
        rmse = float(np.mean(errs))
        log_rows.append({"params": p, "cv_rmse": rmse})
        log.info("%s %s cv RMSE %.2f", algo, p, rmse)
        if rmse < best_rmse:
            best, best_rmse = p, rmse
    return best, log_rows


def evaluate(pred: np.ndarray, test_last: pd.DataFrame) -> dict:
    y = test_last[TARGET].to_numpy()
    res = {"overall": {**regression_metrics(y, pred), "phm08_score": cmapss_score(y, pred)}, "per_subset": {}}
    for sub in sorted(test_last["subset"].unique()):
        m = (test_last["subset"] == sub).to_numpy()
        res["per_subset"][sub] = {**regression_metrics(y[m], pred[m]), "phm08_score": cmapss_score(y[m], pred[m])}
    return res


def main() -> None:
    set_seed()
    train, test, _, _ = load()
    tr_tab, feats = tree_features(train)
    te_tab, _ = tree_features(test)
    te_last = te_tab.loc[te_tab.groupby("engine_id")["_cycle"].idxmax()].reset_index(drop=True)
    X, y, groups = tr_tab[feats], tr_tab[TARGET], tr_tab["engine_id"]
    log.info("train rows %d (%d engines), test engines %d, features %d", len(X), groups.nunique(), len(te_last), len(feats))

    results = {"Training-mean baseline": evaluate(np.full(len(te_last), y.mean()), te_last)}
    lin = make("linear", {}).fit(X, y)
    results["Linear (ridge) baseline"] = evaluate(np.clip(lin.predict(te_last[feats]), 0, 125), te_last)

    for algo in ("rf", "xgb"):
        model_id, name, label = NAMES[algo]
        best, tune_log = tune(algo, X, y, groups)
        model = make(algo, best).fit(X, y)
        pred = np.clip(model.predict(te_last[feats]), 0, 125)
        res = evaluate(pred, te_last)
        results[f"{label} ({name})"] = res
        log.info("%s TEST RMSE %.2f MAE %.2f score %.0f", name, res["overall"]["rmse"], res["overall"]["mae"], res["overall"]["phm08_score"])

        out = model_dir(name)
        joblib.dump({"model": model, "features": feats, "target": TARGET, "name": name, "window": WINDOW,
                     "sensors": SENSORS}, out / "model.joblib")
        pd.DataFrame({"engine_id": te_last["engine_id"], "subset": te_last["subset"], "actual_rul_capped": te_last[TARGET],
                      "predicted_rul_capped": pred, "actual_health_pct": te_last[TARGET] / 1.25,
                      "predicted_health_pct": pred / 1.25}).to_csv(out / "predictions_test.csv", index=False)
        plot_actual_vs_predicted(te_last[TARGET], pred, out / "figures" / "actual_vs_predicted_test.png",
                                 f"{name}\nofficial test set, last cycle (707 engines)", "RUL cycles, capped 125",
                                 groups=te_last["subset"])
        plot_feature_importance(feats, model.feature_importances_, out / "figures" / "feature_importance.png",
                                f"{name}: top features")
        save_json({"model_id": model_id, "model_name": name, "data": "NASA C-MAPSS FD001-FD004 (PROXY)",
                   "target": "rul_capped (cycles, cap 125)", "test": res, "tuning": {"cv": "3-fold GroupKFold by engine",
                   "grid_results": tune_log, "selected": best}, "feature_importance": dict(zip(feats, map(float, model.feature_importances_)))},
                  out / "metrics.json")
        per_sub = {f"{k}": v for k, v in res["per_subset"].items()}
        write_model_card(
            out / "model_card.md", name=name, model_id=model_id, title=f"Engine remaining-useful-life regressor ({label})",
            purpose="Estimate remaining useful life (and the derived 0-100 engine health) from engine sensor history. "
                    "In CARA it develops and benchmarks the engine-health pipeline that the Vehicle Digital Twin uses.",
            data="NASA C-MAPSS FD001-FD004 training engines (709 engines, 160,359 cycles); evaluated on NASA's 707 "
                 "official test engines.",
            match="PROXY: simulated aircraft turbofan engines, NOT passenger-car engines. Do not report as car results.",
            features=feats[:4] + [f"... {len(feats)} in total: last value, {WINDOW}-cycle mean and slope of 14 regime-normalised sensors, cycle, fault-mode count"],
            target="`rul_capped` = min(remaining useful life, 125) cycles. `health_pct` = rul_capped / 1.25.",
            method=f"{label}. Grid `{GRIDS[algo]}`; selected `{best}` by 3-fold GroupKFold (by engine) on training data.",
            validation="Hyperparameters chosen without the test set. Test = last cycle of each official test engine, "
                       "the standard C-MAPSS benchmark protocol.",
            metrics_md="Official test set, all 707 engines (RUL cycles):\n\n"
                       + metrics_table({k: v["overall"] for k, v in results.items()}, cols=("mae", "rmse", "r2"))
                       + "\n\nThis model per subset:\n\n" + metrics_table(per_sub, cols=("mae", "rmse", "r2", "phm08_score")),
            limitations=["Proxy domain (aircraft turbofan simulation).", "RUL cap of 125 is a modelling convention.",
                         "One model across all subsets; per-subset specialised models can score better on FD002/FD004."],
            files=["model.joblib", "metrics.json", "predictions_test.csv", "figures/actual_vs_predicted_test.png",
                   "figures/feature_importance.png"],
        )
        log.info("saved %s", out)


if __name__ == "__main__":
    main()
