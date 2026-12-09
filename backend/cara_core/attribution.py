"""Per-prediction explanations: which inputs pushed this model's prediction up or down, and by how much.

Two methods, each named in the output so nobody mistakes one for the other:

* XGBoost (engine, M05): exact **TreeSHAP** (Lundberg et al., 2018), computed by XGBoost itself
  (`pred_contribs=True`). Each value is the feature's Shapley contribution.
* scikit-learn random forests (battery M01, brakes M07, tyres M09, wellness M11): **decision-path attribution**
  (Saabas, 2014; the "tree interpreter" method). For every tree, each split on the path the input actually took moves
  the prediction from the parent node's value to the child's; that change is credited to the split feature, then the
  trees are averaged. It is fast (only the visited path is read) but, unlike SHAP, it is known to give more credit to
  features split near the root. Full TreeSHAP over these forests (up to 1.9 million nodes) is too slow per request in
  pure Python, so this is the documented trade-off.

Both are ADDITIVE: base value + sum of contributions = the model's prediction (checked in the tests). They explain
the MODEL, not the real car or driver, and they never affect the safety decision.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

TOP_N = 6

# Readable names for the model inputs; anything not listed is shown with underscores replaced.
LABELS = {
    # battery (M01)
    "cumulative_ah_discharged": "Total charge drawn so far (Ah)", "rw_cycles_completed": "Cycles completed",
    "elapsed_days": "Age (days)", "rw_temp_mean_c": "Average cell temperature (°C)",
    "rw_temp_max_c": "Peak cell temperature (°C)", "rw_charge_ah_mean": "Average charge per cycle (Ah)",
    "rw_charge_duration_mean_min": "Average charging time (min)", "rw_discharge_ah_per_cycle": "Discharge per cycle (Ah)",
    "rw_discharge_voltage_mean_v": "Average discharge voltage (V)", "rw_discharge_current_mean_a": "Average discharge current (A)",
    # engine (M05)
    "cycle": "Engine cycles so far", "fault_modes": "Number of fault modes in the fleet",
    # brakes (M07) and tyres (M09)
    "vehicle_mass_kg": "Vehicle mass (kg)", "regen_braking": "Regenerative braking (1 = yes)",
    "type_ICE": "Petrol/diesel car (1 = yes)", "type_HEV": "Hybrid (1 = yes)", "type_PHEV": "Plug-in hybrid (1 = yes)",
    "type_EV": "Electric car (1 = yes)",
    "km_since_pad_replacement": "Km since new brake pads", "km_since_tyre_replacement": "Km since new tyres",
    "braking_energy_mj_per_100km_window": "Braking energy, recent trips (MJ/100 km)",
    "harsh_brakes_per_100km_window": "Harsh brakes, recent trips (/100 km)",
    "harsh_accels_per_100km_window": "Harsh accelerations, recent trips (/100 km)",
    "stops_per_km_window": "Stops per km, recent trips", "highway_share_window": "Highway share, recent trips",
    "mean_pressure_deviation_pct_window": "Tyre pressure off target, recent trips (%)",
    "mean_ambient_temp_c_window": "Outside temperature, recent trips (°C)",
    "pad_avg_braking_energy_mj_per_100km": "Braking energy since new pads (MJ/100 km)",
    "pad_avg_harsh_brakes_per_100km": "Harsh brakes since new pads (/100 km)",
    "pad_avg_stops_per_km": "Stops per km since new pads", "pad_avg_highway_share": "Highway share since new pads",
    "tpms_pressure_psi": "Tyre pressure (psi)", "days_since_tyre_inflation": "Days since tyres were pumped",
    "tyre_avg_mean_pressure_deviation_pct": "Tyre pressure off target since new tyres (%)",
    "tyre_avg_harsh_accels_per_100km": "Harsh accelerations since new tyres (/100 km)",
    "tyre_avg_harsh_brakes_per_100km": "Harsh brakes since new tyres (/100 km)",
    "tyre_avg_highway_share": "Highway share since new tyres",
    "tyre_avg_mean_ambient_temp_c": "Outside temperature since new tyres (°C)",
    # wellness (M11)
    "mood_normal": "Mood: normal (1 = yes)", "mood_happy": "Mood: happy (1 = yes)", "mood_tired": "Mood: tired (1 = yes)",
    "mood_angry": "Mood: angry (1 = yes)", "mood_stressed": "Mood: stressed (1 = yes)",
    "reported_fatigue": "Self-reported fatigue (0-100)", "sleep_provided": "Sleep given (1 = yes)",
    "sleep_hours": "Sleep last night (h)", "hour_sin": "Time of day (sine part)", "hour_cos": "Time of day (cosine part)",
    "continuous_driving_min": "Driving without a break (min)", "harsh_brakes_per_100km": "Harsh brakes on this trip (/100 km)",
    "harsh_accels_per_100km": "Harsh accelerations on this trip (/100 km)", "speed_std_kmh": "Speed variability (km/h)",
    "stops_per_km": "Stops per km on this trip", "hr_provided": "Heart rate given (1 = yes)",
    "heart_rate_bpm": "Heart rate (bpm)",
}

# NASA C-MAPSS sensor meanings (Saxena et al., 2008) for the engine model's sensor_<n>_<stat> inputs.
CMAPSS_SENSORS = {
    2: "LPC outlet temperature", 3: "HPC outlet temperature", 4: "LPT outlet temperature", 7: "HPC outlet pressure",
    8: "Fan speed", 9: "Core speed", 11: "HPC static pressure", 12: "Fuel flow ratio", 13: "Corrected fan speed",
    14: "Corrected core speed", 15: "Bypass ratio", 17: "Bleed enthalpy", 20: "HPT coolant bleed",
    21: "LPT coolant bleed",
}
SENSOR_STATS = {"last": "latest", "mean30": "30-cycle average", "slope30": "30-cycle trend"}


def label(feature: str) -> str:
    if feature in LABELS:
        return LABELS[feature]
    parts = feature.split("_")
    if len(parts) == 3 and parts[0] == "sensor" and parts[1].isdigit() and parts[2] in SENSOR_STATS:
        name = CMAPSS_SENSORS.get(int(parts[1]), f"Sensor {parts[1]}")
        return f"{name}, {SENSOR_STATS[parts[2]]}"
    text = feature.replace("_", " ").strip()
    return text[:1].upper() + text[1:]


def _summary(method: str, base: float, contrib: np.ndarray, features: list[str], row: pd.Series,
             prediction: float, target: str, unit: str) -> dict:
    order = np.argsort(-np.abs(contrib))
    top = order[:TOP_N]
    rest = float(contrib[order[TOP_N:]].sum()) if len(order) > TOP_N else 0.0

    def val(v):
        return None if pd.isna(v) else round(float(v), 4)

    return {
        "method": method,
        "target": target, "unit": unit,
        "base_value": round(float(base), 4),
        "prediction": round(float(prediction), 4),
        "additivity_error": round(float(base + contrib.sum() - prediction), 6),
        "top": [{"feature": features[i], "label": label(features[i]), "value": val(row.iloc[i]),
                 "contribution": round(float(contrib[i]), 4)} for i in top],
        "other_features": {"count": max(0, len(features) - TOP_N), "contribution": round(rest, 4)},
        "note": "Explains the model's prediction for this input, not the real component or driver. It does not "
                "affect the safety recommendation, which comes only from the Table II rules.",
    }


def xgboost_shap(model, X: pd.DataFrame, target: str, unit: str) -> dict:
    import xgboost as xgb
    contribs = model.get_booster().predict(xgb.DMatrix(X, feature_names=list(X.columns)), pred_contribs=True)[0]
    contrib, base = np.asarray(contribs[:-1], dtype=float), float(contribs[-1])
    prediction = float(model.predict(X)[0])
    return _summary("TreeSHAP (exact Shapley values, computed by XGBoost)", base, contrib, list(X.columns),
                    X.iloc[0], prediction, target, unit)


def forest_path(model, X: pd.DataFrame, target: str, unit: str, class_index: int | None = None) -> dict:
    """Decision-path attribution for a RandomForestRegressor, or one class's probability of a classifier."""
    n_feat = X.shape[1]
    contrib = np.zeros(n_feat)
    base = 0.0
    # One call for the whole forest: an indicator matrix of visited nodes, with tree i in columns ptr[i]:ptr[i+1].
    indicator, ptr = model.decision_path(X)
    visited = np.sort(indicator.indices)
    for i, est in enumerate(model.estimators_):
        tree = est.tree_
        values = tree.value[:, 0, :]                    # regression: [mean]; classification: class fractions
        if class_index is None:
            node_val = values[:, 0]
        else:
            totals = values.sum(axis=1)                 # robust to counts or fractions
            node_val = values[:, class_index] / np.where(totals > 0, totals, 1)
        # scikit-learn numbers nodes so that a child always has a higher id than its parent: sorted = root -> leaf
        lo, hi = np.searchsorted(visited, [ptr[i], ptr[i + 1]])
        path = visited[lo:hi] - ptr[i]
        base += node_val[path[0]]
        for parent, child in zip(path[:-1], path[1:]):
            contrib[tree.feature[parent]] += node_val[child] - node_val[parent]
    k = len(model.estimators_)
    base, contrib = base / k, contrib / k
    if class_index is None:
        prediction = float(model.predict(X)[0])
    else:
        prediction = float(model.predict_proba(X)[0][class_index])
    return _summary("Decision-path attribution (Saabas / tree interpreter), averaged over the forest's trees",
                    base, contrib, list(X.columns), X.iloc[0], prediction, target, unit)


def explain(model, X: pd.DataFrame, target: str, unit: str, class_index: int | None = None) -> dict | None:
    """Attribution for one prediction, or None if the model type is not supported (never raises into a twin)."""
    try:
        if type(model).__name__.startswith("XGB"):
            return xgboost_shap(model, X, target, unit)
        if hasattr(model, "estimators_"):
            return forest_path(model, X, target, unit, class_index)
    except Exception as e:                                    # an explanation must never break an assessment
        return {"method": "unavailable", "error": f"{type(e).__name__}: {str(e)[:120]}"}
    return None
