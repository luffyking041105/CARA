"""Vehicle Digital Twin: component health from the trained models, and the Vehicle Health Score (draft Eq. 1).

    VHS = 0.25*battery + 0.30*brakes + 0.25*engine + 0.20*tires          (each 0-100)

Component models (see ml/MODEL_REGISTRY.md):
  battery  M01 cara_veh_battery_soh_rf_v1   REAL      health = predicted state of health (SOH %)
  engine   M05 cara_veh_engine_rul_xgb_v1   PROXY     health = min(RUL, 125) / 1.25 from C-MAPSS-format sensor history
  brakes   M07 cara_veh_brake_health_rf_v1  SYNTHETIC health of the brake pads from usage since the last replacement
  tires    M09 cara_veh_tire_health_rf_v1   SYNTHETIC health of the tyre tread from usage since the last replacement
  battery forecast  M03 cara_veh_battery_soh_lstm_v1 (5-seed LSTM ensemble): SOH at the NEXT capacity check only.
                    Its long-horizon rollout was worse than a linear fade, so longer forecasts are not offered.

Every model value comes with `expected_error`: the RMSE that model achieved on held-out data (per vehicle type for
brakes and tyres), and `confidence` = "lower" where that error is clearly above the model's overall error (for
example electric cars, of which the training data has only 3).

Every feature below is built exactly as in the training scripts (parity is tested in backend/tests). A component
can instead be given as a direct value (for example a what-if value typed on screen); its `source` is then reported
as given, so the UI can label it as simulated or manual.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from .attribution import explain
from .config import COMPONENT_KEYS, DATA_LABELS, MODEL_NAMES, VHS_WEIGHTS, clamp, round1, snap
from .model_store import ModelNotAvailable, load_bundle, load_json, model_path

VEHICLE_TYPES = ("ICE", "HEV", "PHEV", "EV")
RUL_CAP = 125.0

# Telematics summary of one ~2,000 km driving window (computed from trips as in ml/preprocessing/vehicle_ved.py).
WINDOW_KEYS = ("braking_energy_mj_per_100km", "harsh_brakes_per_100km", "harsh_accels_per_100km", "stops_per_km",
               "highway_share", "mean_pressure_deviation_pct", "mean_ambient_temp_c")


# ----------------------------------------------------------------------------------------------------------------------
# Inputs
# ----------------------------------------------------------------------------------------------------------------------
@dataclass
class VehicleProfile:
    vehicle_type: str        # ICE | HEV | PHEV | EV
    mass_kg: float

    def __post_init__(self):
        if self.vehicle_type not in VEHICLE_TYPES:
            raise ValueError(f"vehicle_type must be one of {VEHICLE_TYPES}")

    @property
    def regen_braking(self) -> int:
        return int(self.vehicle_type != "ICE")


@dataclass
class BrakeInput:
    km_since_pad_replacement: float
    windows_since_replacement: list[dict]   # oldest first; the last one is the current window


@dataclass
class TyreInput:
    km_since_tyre_replacement: float
    tpms_pressure_psi: float
    days_since_tyre_inflation: float
    windows_since_replacement: list[dict]


@dataclass
class EngineInput:
    history: pd.DataFrame     # one row per cycle: cycle, op_setting_1..3, sensor_* (C-MAPSS format), oldest first
    fault_modes: int = 1      # 1 or 2 (C-MAPSS subsets FD001/FD002 = 1, FD003/FD004 = 2)


@dataclass
class BatteryHistory:
    """Measured capacity checks of the battery, oldest first (at least 4), for the next-check forecast (M03)."""
    checks: list[dict]                 # each {"soh_pct": ..., "cumulative_ah_discharged": ...}
    planned_ah_until_next: float       # Ah the battery is expected to discharge before the next check


@dataclass
class DirectValue:
    health: float             # 0-100
    source: str = "manual"    # e.g. "simulated", "manual", "workshop measurement"


@dataclass
class VehicleObservation:
    profile: VehicleProfile | None = None
    battery: dict | DirectValue | None = None          # dict = M01 feature values
    battery_history: BatteryHistory | None = None      # optional: adds the M03 next-check forecast
    engine: EngineInput | DirectValue | None = None
    brakes: BrakeInput | DirectValue | None = None
    tires: TyreInput | DirectValue | None = None
    notes: list[str] = field(default_factory=list)


# ----------------------------------------------------------------------------------------------------------------------
# Feature builders (identical to training)
# ----------------------------------------------------------------------------------------------------------------------
def _type_onehot(profile: VehicleProfile) -> dict:
    return {f"type_{t}": int(profile.vehicle_type == t) for t in VEHICLE_TYPES}


def _window_stats(windows: list[dict]) -> tuple[dict, dict]:
    if not windows:
        raise ValueError("at least one driving window since the last replacement is needed")
    missing = [k for k in WINDOW_KEYS if any(k not in w for w in windows)]
    if missing:
        raise ValueError(f"driving windows are missing {missing}")
    current = windows[-1]
    avg = {k: float(np.mean([w[k] for w in windows])) for k in WINDOW_KEYS}  # expanding mean since replacement
    return current, avg


def brake_features(profile: VehicleProfile, x: BrakeInput) -> dict:
    cur, avg = _window_stats(x.windows_since_replacement)
    return {"vehicle_mass_kg": profile.mass_kg, "regen_braking": profile.regen_braking, **_type_onehot(profile),
            "km_since_pad_replacement": x.km_since_pad_replacement,
            "braking_energy_mj_per_100km_window": cur["braking_energy_mj_per_100km"],
            "harsh_brakes_per_100km_window": cur["harsh_brakes_per_100km"],
            "stops_per_km_window": cur["stops_per_km"], "highway_share_window": cur["highway_share"],
            "pad_avg_braking_energy_mj_per_100km": avg["braking_energy_mj_per_100km"],
            "pad_avg_harsh_brakes_per_100km": avg["harsh_brakes_per_100km"],
            "pad_avg_stops_per_km": avg["stops_per_km"], "pad_avg_highway_share": avg["highway_share"]}


def tyre_features(profile: VehicleProfile, x: TyreInput) -> dict:
    cur, avg = _window_stats(x.windows_since_replacement)
    return {"vehicle_mass_kg": profile.mass_kg, "regen_braking": profile.regen_braking, **_type_onehot(profile),
            "km_since_tyre_replacement": x.km_since_tyre_replacement, "tpms_pressure_psi": x.tpms_pressure_psi,
            "days_since_tyre_inflation": x.days_since_tyre_inflation,
            "mean_pressure_deviation_pct_window": cur["mean_pressure_deviation_pct"],
            "harsh_brakes_per_100km_window": cur["harsh_brakes_per_100km"],
            "harsh_accels_per_100km_window": cur["harsh_accels_per_100km"],
            "highway_share_window": cur["highway_share"], "mean_ambient_temp_c_window": cur["mean_ambient_temp_c"],
            "tyre_avg_mean_pressure_deviation_pct": avg["mean_pressure_deviation_pct"],
            "tyre_avg_harsh_accels_per_100km": avg["harsh_accels_per_100km"],
            "tyre_avg_harsh_brakes_per_100km": avg["harsh_brakes_per_100km"],
            "tyre_avg_highway_share": avg["highway_share"], "tyre_avg_mean_ambient_temp_c": avg["mean_ambient_temp_c"]}


def _slope(y: np.ndarray) -> float:
    """Least-squares slope against the sample index (training: engine_features._rolling_slope, min 2 points)."""
    if len(y) < 2:
        return 0.0
    t = np.arange(len(y), dtype=float)
    n, st, sy, stt, sty = len(y), t.sum(), y.sum(), (t * t).sum(), (t * y).sum()
    den = n * stt - st * st
    return float((n * sty - st * sy) / den) if den else 0.0


def engine_features(x: EngineInput, norm: dict) -> dict:
    h = x.history.sort_values("cycle")
    need = ["cycle", *norm["ops"], *norm["sensors"]]
    missing = [c for c in need if c not in h.columns]
    if missing:
        raise ValueError(f"engine history is missing columns {missing}")
    if x.fault_modes not in (1, 2):
        raise ValueError("fault_modes must be 1 or 2")
    regime = norm["kmeans"].predict(h[norm["ops"]].round(norm["ops_rounding"]))
    z = (h[norm["sensors"]].to_numpy(float) - norm["regime_mean"].loc[regime].to_numpy()) \
        / norm["regime_std"].loc[regime].to_numpy()
    w = z[-norm["window"]:]
    feats = {"cycle": float(h["cycle"].iloc[-1]), "fault_modes": x.fault_modes}
    for j, s in enumerate(norm["sensors"]):
        feats[f"{s}_last"] = float(w[-1, j])
        feats[f"{s}_mean{norm['window']}"] = float(w[:, j].mean())
        feats[f"{s}_slope{norm['window']}"] = _slope(w[:, j])
    return feats


LSTM_WINDOW = 4
LSTM_SCALE = {"soh": 100.0, "cum_ah": 1000.0, "gap_ah": 100.0, "target": 10.0}   # as in train_battery_soh_lstm.py
LSTM_NAME = "cara_veh_battery_soh_lstm_v1"
_lstm_models: list | None = None


def battery_lstm_input(h: BatteryHistory) -> np.ndarray:
    """Model input exactly as windows()/step_features() in training: last 4 checks of (SOH, cumulative Ah, Ah until
    the following check); for the newest check that gap is the planned usage."""
    if len(h.checks) < LSTM_WINDOW:
        raise ValueError(f"the battery forecast needs at least {LSTM_WINDOW} capacity checks")
    if h.planned_ah_until_next <= 0:
        raise ValueError("planned_ah_until_next must be positive")
    last = h.checks[-LSTM_WINDOW:]
    soh = np.array([c["soh_pct"] for c in last], float)
    cum = np.array([c["cumulative_ah_discharged"] for c in last], float)
    if np.any(np.diff(cum) < 0):
        raise ValueError("cumulative_ah_discharged must not decrease between checks")
    gap = np.append(np.diff(cum), h.planned_ah_until_next)
    x = np.stack([soh / LSTM_SCALE["soh"], cum / LSTM_SCALE["cum_ah"], gap / LSTM_SCALE["gap_ah"]], axis=-1)
    return x[None].astype(np.float32)


def _load_lstm() -> list:
    global _lstm_models
    if _lstm_models is None:
        try:
            import os
            os.environ.setdefault("TF_CPP_MIN_LOG_LEVEL", "2")
            import tensorflow as tf
        except ImportError as e:
            raise ModelNotAvailable("the battery forecast (M03) needs TensorFlow: pip install tensorflow") from e
        paths = sorted(model_path(LSTM_NAME, "metrics.json").parent.glob("model_seed*.keras"))
        if not paths:
            raise ModelNotAvailable(f"no {LSTM_NAME} model files found")
        _lstm_models = [tf.keras.models.load_model(p) for p in paths]
    return _lstm_models


def battery_forecast(h: BatteryHistory) -> dict:
    x = battery_lstm_input(h)
    models = _load_lstm()
    delta = float(np.mean([m(x, training=False).numpy().ravel()[0] for m in models])) * LSTM_SCALE["target"]
    last = float(h.checks[-1]["soh_pct"])
    err = load_json(LSTM_NAME, "metrics.json")["one_step_ahead"]["lstm"]["rmse"]
    return {"model": LSTM_NAME, "data_label": "REAL (NASA Li-ion cells, lab)", "next_check_soh_pct": last + delta,
            "change_pct_points": delta, "after_ah": h.planned_ah_until_next, "ensemble_size": len(models),
            "expected_error": err, "horizon": "next capacity check only"}


def expected_error(component: str, profile: VehicleProfile | None) -> dict:
    """Held-out RMSE of the component model, in health points; per vehicle type where it was measured."""
    name = MODEL_NAMES[component]
    m = load_json(name, "metrics.json")
    if component == "battery":
        overall = m["this_model_loco"]["overall"]["rmse"]
        return {"expected_error": overall, "error_basis": "leave-one-cell-out RMSE, SOH points", "confidence": "normal"}
    if component == "engine":
        return {"expected_error": m["test"]["overall"]["rmse"] / 1.25,
                "error_basis": "official C-MAPSS test RMSE, converted to health points", "confidence": "normal"}
    overall = m["test"]["rmse"]
    per_type = m.get("test_per_vehicle_type", {})
    if profile is not None and profile.vehicle_type in per_type:
        err = per_type[profile.vehicle_type]["rmse"]
        low = err >= 1.3 * overall
        out = {"expected_error": err, "error_basis": f"held-out RMSE for {profile.vehicle_type} vehicles",
               "confidence": "lower" if low else "normal"}
        if low:
            out["confidence_note"] = (f"{profile.vehicle_type} error {err:.1f} vs {overall:.1f} overall"
                                      + ("; the training data has only 3 electric cars" if profile.vehicle_type == "EV"
                                         else ""))
        return out
    return {"expected_error": overall, "error_basis": "held-out RMSE, all vehicles", "confidence": "normal"}


def _predict(bundle: dict, feats: dict) -> float:
    return float(bundle["model"].predict(pd.DataFrame([feats])[bundle["features"]])[0])


# What each model predicts, in the words shown beside its explanation.
EXPLAIN_TARGET = {"battery": ("predicted state of health", "% SOH"),
                  "engine": ("predicted remaining useful life", "cycles"),
                  "brakes": ("predicted brake health", "health points"),
                  "tires": ("predicted tyre health", "health points")}


def _explain(component: str, bundle: dict, feats: dict) -> dict | None:
    target, unit = EXPLAIN_TARGET[component]
    return explain(bundle["model"], pd.DataFrame([feats])[bundle["features"]], target, unit)


# ----------------------------------------------------------------------------------------------------------------------
# Twin
# ----------------------------------------------------------------------------------------------------------------------
def compute_vhs(health: dict) -> float:
    """Unrounded VHS, as computeVHSExact() in frontend/src/data/vehicleHealth.js."""
    total = 0.0
    for k in COMPONENT_KEYS:
        total += VHS_WEIGHTS[k] * health[k]
    return snap(total)


class VehicleTwin:
    def _model_result(self, component: str, raw: float, health: float, profile: VehicleProfile | None,
                      extra: dict | None = None) -> dict:
        name = MODEL_NAMES[component]
        return {"health": health, "source": "model", "model": name, "data_label": DATA_LABELS[name],
                "raw_prediction": raw, **expected_error(component, profile), **(extra or {})}

    def component_health(self, component: str, value, profile: VehicleProfile | None) -> dict:
        if isinstance(value, DirectValue):
            if not 0 <= value.health <= 100:
                raise ValueError(f"{component} health must be within 0-100")
            return {"health": float(value.health), "source": value.source, "model": None}
        if value is None:
            raise ValueError(f"no input for {component}")
        bundle = load_bundle(MODEL_NAMES[component])
        if component == "battery":
            raw = _predict(bundle, value)
            return self._model_result(component, raw, clamp(raw, 0, 100), profile,
                                      {"unit": "SOH % of first capacity", "attribution": _explain(component, bundle, value)})
        if component == "engine":
            norm = load_bundle(MODEL_NAMES["engine"], "regime_normaliser.joblib")
            feats = engine_features(value, norm)
            rul = clamp(_predict(bundle, feats), 0, RUL_CAP)
            return self._model_result(component, rul, rul / 1.25, profile,
                                      {"rul_cycles_capped": rul, "attribution": _explain(component, bundle, feats)})
        if profile is None:
            raise ValueError(f"{component} model needs the vehicle profile (type and mass)")
        feats = brake_features(profile, value) if component == "brakes" else tyre_features(profile, value)
        raw = _predict(bundle, feats)
        return self._model_result(component, raw, clamp(raw, 0, 100), profile,
                                  {"attribution": _explain(component, bundle, feats)})

    def assess(self, obs: VehicleObservation) -> dict:
        comps = {k: self.component_health(k, getattr(obs, k), obs.profile) for k in COMPONENT_KEYS}
        if obs.battery_history is not None:
            comps["battery"]["forecast"] = battery_forecast(obs.battery_history)
        health = {k: v["health"] for k, v in comps.items()}
        vhs_exact = compute_vhs(health)
        return {"twin": "vehicle", "components": comps, "health": health, "vhs_exact": vhs_exact,
                "vhs": round1(vhs_exact), "method": "VHS = 0.25 battery + 0.30 brakes + 0.25 engine + 0.20 tires "
                "(draft Eq. 1)", "notes": obs.notes}
