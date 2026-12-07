"""Train brake and tyre health regressors on the SYNTHETIC dataset cara_synth_vehicle_component_wear_v1.

  M07 cara_veh_brake_health_rf_v1    M08 cara_veh_brake_health_xgb_v1
  M09 cara_veh_tire_health_rf_v1     M10 cara_veh_tire_health_xgb_v1

Data      : simulated wear driven by REAL VED driving (see ml/synthetic/generate_vehicle_component_wear.py).
            Hidden simulator factors are never model inputs.
Features  : what the Vehicle Digital Twin can observe: vehicle type / mass / regen, distance since replacement,
            telematics behaviour of the last ~2,000 km window, TPMS pressure, and running averages of those
            telematics values since the last replacement (the twin keeps history).
Split     : 20 % of VEHICLES held out as the test set (GroupShuffleSplit); hyperparameters tuned by 5-fold
            GroupKFold by vehicle on the remaining 80 %. No vehicle appears in both training and test data.
Baselines : training mean; "mileage only" linear model (distance since replacement + vehicle type), i.e. a fixed
            service-interval heuristic.

Run from the repository root:  python ml/training/vehicle/train_component_health_models.py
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
from sklearn.linear_model import LinearRegression  # noqa: E402
from sklearn.model_selection import GroupKFold, GroupShuffleSplit  # noqa: E402
from xgboost import XGBRegressor  # noqa: E402

from common_training import (SEED, get_logger, metrics_table, model_dir, plot_actual_vs_predicted,  # noqa: E402
                             plot_feature_importance, processed, regression_metrics, save_json, set_seed,
                             write_model_card)

log = get_logger("component_health")
TYPES = ["ICE", "HEV", "PHEV", "EV"]
WINDOW_COLS = ["braking_energy_mj_per_100km_window", "harsh_brakes_per_100km_window", "harsh_accels_per_100km_window",
               "stops_per_km_window", "highway_share_window", "mean_pressure_deviation_pct_window",
               "mean_ambient_temp_c_window"]
COMMON = ["vehicle_mass_kg", "regen_braking"] + [f"type_{t}" for t in TYPES]
TASKS = {
    "brake": {"target": "brake_health_pct", "life": "km_since_pad_replacement",
              "features": COMMON + ["km_since_pad_replacement", "braking_energy_mj_per_100km_window",
                                    "harsh_brakes_per_100km_window", "stops_per_km_window", "highway_share_window",
                                    "pad_avg_braking_energy_mj_per_100km", "pad_avg_harsh_brakes_per_100km",
                                    "pad_avg_stops_per_km", "pad_avg_highway_share"],
              "ids": {"rf": ("M07", "cara_veh_brake_health_rf_v1"), "xgb": ("M08", "cara_veh_brake_health_xgb_v1")},
              "title": "Brake-pad health"},
    "tire": {"target": "tyre_health_pct", "life": "km_since_tyre_replacement",
             "features": COMMON + ["km_since_tyre_replacement", "tpms_pressure_psi", "days_since_tyre_inflation",
                                   "mean_pressure_deviation_pct_window", "harsh_brakes_per_100km_window",
                                   "harsh_accels_per_100km_window", "highway_share_window", "mean_ambient_temp_c_window",
                                   "tyre_avg_mean_pressure_deviation_pct", "tyre_avg_harsh_accels_per_100km",
                                   "tyre_avg_harsh_brakes_per_100km", "tyre_avg_highway_share",
                                   "tyre_avg_mean_ambient_temp_c"],
             "ids": {"rf": ("M09", "cara_veh_tire_health_rf_v1"), "xgb": ("M10", "cara_veh_tire_health_xgb_v1")},
             "title": "Tyre-tread health"},
}
GRIDS = {"rf": {"n_estimators": [300], "max_depth": [None, 16], "min_samples_leaf": [2, 8], "max_features": [0.5]},
         "xgb": {"n_estimators": [600], "max_depth": [4, 6], "learning_rate": [0.05], "subsample": [0.8],
                 "colsample_bytree": [0.8], "min_child_weight": [5]}}


def load() -> pd.DataFrame:
    df = pd.read_csv(processed("synthetic_vehicle_component_wear", "component_wear_snapshots.csv"))
    for t in TYPES:
        df[f"type_{t}"] = (df["vehicle_type"] == t).astype(int)
    df["regen_braking"] = df["regen_braking"].astype(int)
    df = df.sort_values(["veh_id", "odometer_km"]).reset_index(drop=True)
    for task in TASKS.values():  # life id increases whenever the component is replaced (distance counter resets)
        life_col = task["life"]
        df[f"{life_col}_life"] = (df.groupby("veh_id")[life_col].diff() < 0).groupby(df["veh_id"]).cumsum()
    # Running means of the telematics windows since the last replacement of each component (the twin keeps history)
    for prefix, life_col in (("pad_avg_", "km_since_pad_replacement"), ("tyre_avg_", "km_since_tyre_replacement")):
        grp = df.groupby([df["veh_id"], df[f"{life_col}_life"]])
        for col in WINDOW_COLS:
            df[prefix + col.removesuffix("_window")] = grp[col].transform(lambda s: s.expanding().mean())
    return df


def make(algo: str, p: dict):
    if algo == "rf":
        return RandomForestRegressor(random_state=SEED, n_jobs=-1, **p)
    return XGBRegressor(random_state=SEED, n_jobs=-1, tree_method="hist", **p)


def tune(algo, X, y, g):
    best, best_rmse, rows = None, np.inf, []
    for vals in product(*GRIDS[algo].values()):
        p = dict(zip(GRIDS[algo], vals))
        errs = [np.sqrt(np.mean((make(algo, p).fit(X.iloc[a], y.iloc[a]).predict(X.iloc[b]) - y.iloc[b]) ** 2))
                for a, b in GroupKFold(n_splits=5).split(X, y, g)]
        rows.append({"params": p, "cv_rmse": float(np.mean(errs))})
        if rows[-1]["cv_rmse"] < best_rmse:
            best, best_rmse = p, rows[-1]["cv_rmse"]
    return best, rows


def main() -> None:
    set_seed()
    df = load()
    tr_idx, te_idx = next(GroupShuffleSplit(n_splits=1, test_size=0.2, random_state=SEED).split(df, groups=df["veh_id"]))
    train, test = df.iloc[tr_idx], df.iloc[te_idx]
    log.info("snapshots train %d (%d vehicles), test %d (%d vehicles)", len(train), train["veh_id"].nunique(),
             len(test), test["veh_id"].nunique())
    for key, task in TASKS.items():
        feats, target = task["features"], task["target"]
        Xtr, ytr, Xte, yte = train[feats], train[target], test[feats], test[target]
        res = {"Training-mean baseline": regression_metrics(yte, np.full(len(yte), ytr.mean()))}
        base_cols = [task["life"]] + [f"type_{t}" for t in TYPES]
        lin = LinearRegression().fit(train[base_cols], ytr)
        res["Mileage-only linear baseline (service interval)"] = regression_metrics(yte, lin.predict(test[base_cols]))
        fitted = {}
        for algo in ("rf", "xgb"):
            best, tune_rows = tune(algo, Xtr, ytr, train["veh_id"])
            m = make(algo, best).fit(Xtr, ytr)
            pred = np.clip(m.predict(Xte), -5, 100)
            fitted[algo] = (m, pred, best, tune_rows)
            res[f"{'Random Forest' if algo == 'rf' else 'XGBoost'} ({task['ids'][algo][1]})"] = regression_metrics(yte, pred)
            log.info("%s %s TEST RMSE %.2f MAE %.2f R2 %.3f", key, algo, *(res[list(res)[-1]][k] for k in ("rmse", "mae", "r2")))
        for algo, (m, pred, best, tune_rows) in fitted.items():
            model_id, name = task["ids"][algo]
            label = "Random Forest" if algo == "rf" else "XGBoost"
            out = model_dir(name)
            joblib.dump({"model": m, "features": feats, "target": target, "name": name}, out / "model.joblib")
            pd.DataFrame({"veh_id": test["veh_id"], "vehicle_type": test["vehicle_type"], "odometer_km": test["odometer_km"],
                          "actual": yte, "predicted": pred}).to_csv(out / "predictions_test.csv", index=False)
            plot_actual_vs_predicted(yte, pred, out / "figures" / "actual_vs_predicted_test.png",
                                     f"{name}\nheld-out vehicles (synthetic)", "health %", groups=test["vehicle_type"])
            plot_feature_importance(feats, m.feature_importances_, out / "figures" / "feature_importance.png", name)
            per_type = {t: regression_metrics(yte[test["vehicle_type"] == t], pred[(test["vehicle_type"] == t).to_numpy()])
                        for t in TYPES if (test["vehicle_type"] == t).any()}
            save_json({"model_id": model_id, "model_name": name, "data": "SYNTHETIC cara_synth_vehicle_component_wear_v1",
                       "target": target, "test": res[f"{label} ({name})"], "test_per_vehicle_type": per_type,
                       "comparison_same_test_set": res, "tuning": {"cv": "5-fold GroupKFold by vehicle", "grid": tune_rows,
                       "selected": best}, "feature_importance": dict(zip(feats, map(float, m.feature_importances_)))},
                      out / "metrics.json")
            write_model_card(
                out / "model_card.md", name=name, model_id=model_id, title=f"{task['title']} regressor ({label})",
                purpose=f"Estimate {task['title'].lower()} (0-100 %) for the CARA Vehicle Digital Twin from telematics "
                        "and TPMS data, so inspections can be recommended before the component is worn out.",
                data=f"cara_synth_vehicle_component_wear_v1: {df['veh_id'].nunique()} real VED vehicles, "
                     f"{len(df)} inspection snapshots over a simulated 150,000 km each.",
                match="SYNTHETIC labels (physics-motivated wear simulation) driven by REAL driving behaviour from VED. "
                      "No open dataset of brake or tyre wear exists. Report results as simulation-based.",
                features=feats, target=f"`{target}`: simulated true {task['title'].lower()} (100 = new, 0 = replacement limit).",
                method=f"{label}; grid `{GRIDS[algo]}`; selected `{best}` by 5-fold GroupKFold (by vehicle).",
                validation="20 % of vehicles held out entirely as the test set; tuning on the other 80 % only.",
                metrics_md="Held-out vehicles (health percentage points):\n\n" + metrics_table(res)
                           + "\n\nThis model per vehicle type:\n\n" + metrics_table(per_type),
                limitations=["Labels come from a simulator; the model can only be as right as the wear assumptions.",
                             "Hidden per-vehicle factors (pad / tyre compound, alignment, leak rate) bound achievable accuracy.",
                             "Needs validation against real inspection records before any real-world use."],
                files=["model.joblib", "metrics.json", "predictions_test.csv", "figures/actual_vs_predicted_test.png",
                       "figures/feature_importance.png"],
            )
            log.info("saved %s", out)


if __name__ == "__main__":
    main()
