"""Converts validated API requests into cara_core observations, and cara_core results into plain JSON."""

from __future__ import annotations

import json
import logging
import math
import time

import numpy as np
import pandas as pd

from cara_core import (BrakeInput, DirectValue, DriverObservation, EngineInput, EnvironmentObservation, TyreInput,
                       VehicleObservation, VehicleProfile)
from cara_core.config import MODEL_NAMES, MODELS_DIR
from cara_core.model_store import ModelNotAvailable, load_bundle, load_json
from cara_core.vehicle_twin import LSTM_NAME, BatteryHistory, _load_lstm

from . import schemas as s

log = logging.getLogger("cara.api")


# ---------------------------------------------------------------- request -> observation
def environment_obs(e: s.EnvironmentIn) -> EnvironmentObservation:
    return EnvironmentObservation(weather=e.weather, road=e.road, visibility_km=e.visibility_km,
                                  traffic_density=e.traffic_density, traffic_volume_vph=e.traffic_volume_vph,
                                  source=e.source)


def _direct(x: s.DirectHealthIn) -> DirectValue:
    return DirectValue(x.health, x.source)


def vehicle_obs(v: s.VehicleIn) -> VehicleObservation:
    profile = VehicleProfile(v.profile.vehicle_type, v.profile.mass_kg) if v.profile else None
    battery = _direct(v.battery) if isinstance(v.battery, s.DirectHealthIn) else dict(v.battery.features)
    engine = _direct(v.engine) if isinstance(v.engine, s.DirectHealthIn) else \
        EngineInput(pd.DataFrame(v.engine.history), v.engine.fault_modes)
    brakes = _direct(v.brakes) if isinstance(v.brakes, s.DirectHealthIn) else \
        BrakeInput(v.brakes.km_since_pad_replacement, [w.model_dump() for w in v.brakes.windows_since_replacement])
    tires = _direct(v.tires) if isinstance(v.tires, s.DirectHealthIn) else \
        TyreInput(v.tires.km_since_tyre_replacement, v.tires.tpms_pressure_psi, v.tires.days_since_tyre_inflation,
                  [w.model_dump() for w in v.tires.windows_since_replacement])
    history = None
    if v.battery_history:
        history = BatteryHistory([c.model_dump() for c in v.battery_history.checks],
                                 v.battery_history.planned_ah_until_next)
    return VehicleObservation(profile=profile, battery=battery, engine=engine, brakes=brakes, tires=tires,
                              battery_history=history)


def driver_obs(d: s.DriverIn) -> DriverObservation:
    trip = None
    if d.trip_samples:
        trip = pd.DataFrame([t.model_dump() for t in d.trip_samples])
        if trip["outside_air_temp_c"].isna().all():
            trip = trip.drop(columns="outside_air_temp_c")
    return DriverObservation(
        reported_mood=d.reported_mood, reported_fatigue=d.reported_fatigue, hour_of_day=d.hour_of_day,
        continuous_driving_min=d.continuous_driving_min, behaviour=d.behaviour.model_dump() if d.behaviour else None,
        sleep_hours=d.sleep_hours, heart_rate_bpm=d.heart_rate_bpm, trip_samples=trip,
        physiology=d.physiology.model_dump() if d.physiology else None)


# ---------------------------------------------------------------- result -> JSON
def jsonable(o):
    """Plain JSON types only (numpy scalars -> Python numbers; NaN / inf -> null)."""
    if isinstance(o, dict):
        return {str(k): jsonable(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [jsonable(v) for v in o]
    if isinstance(o, (np.bool_, bool)):
        return bool(o)
    if isinstance(o, (np.integer,)):
        return int(o)
    if isinstance(o, (np.floating, float)):
        f = float(o)
        return None if math.isnan(f) or math.isinf(f) else f
    return o


# ---------------------------------------------------------------- models
STATUS: dict[str, dict] = {}


def preload_models() -> None:
    """Load every model once at start-up so the first request is fast; record failures instead of crashing."""
    names = list(MODEL_NAMES.values()) + ["cara_drv_stress_rf_v1"]
    for name in names:
        t0 = time.perf_counter()
        try:
            load_bundle(name)
            if name == MODEL_NAMES["engine"]:
                load_bundle(name, "regime_normaliser.joblib")
            if name == MODEL_NAMES["driver"]:
                load_json(name, "decision_threshold.json")
            STATUS[name] = {"loaded": True, "seconds": round(time.perf_counter() - t0, 2)}
        except (ModelNotAvailable, OSError) as e:
            STATUS[name] = {"loaded": False, "error": str(e)}
    t0 = time.perf_counter()
    try:
        _load_lstm()
        STATUS[LSTM_NAME] = {"loaded": True, "seconds": round(time.perf_counter() - t0, 2)}
    except ModelNotAvailable as e:
        STATUS[LSTM_NAME] = {"loaded": False, "error": str(e)}
    for k, v in STATUS.items():
        log.info("model %-40s %s", k, "loaded" if v["loaded"] else f"NOT AVAILABLE: {v['error']}")


def model_catalogue() -> list[dict]:
    """Model cards in brief, read from ml/models/*/metrics.json (the registry's numbers)."""
    out = []
    for d in sorted(p for p in MODELS_DIR.iterdir() if (p / "metrics.json").exists()):
        m = json.loads((d / "metrics.json").read_text(encoding="utf-8"))
        bundle_features = None
        if (d / "model.joblib").exists() and d.name in STATUS and STATUS[d.name].get("loaded"):
            bundle_features = load_bundle(d.name).get("features")
        out.append({"model_id": m.get("model_id"), "model_name": d.name, "data": m.get("data"),
                    "task": m.get("task") or m.get("target"), "loaded": STATUS.get(d.name, {}).get("loaded"),
                    "used_by_twins": d.name in MODEL_NAMES.values() or d.name in (LSTM_NAME, "cara_drv_stress_rf_v1"),
                    "inputs": bundle_features, "model_card": f"ml/models/{d.name}/model_card.md"})
    return out
