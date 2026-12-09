"""Driver Digital Twin: driver wellness from M11 cara_drv_wellness_rf_v1 plus the reported mood.

Inputs are what CARA can actually observe in this software-only prototype: the mood and fatigue the driver REPORTS
(manual input; there is no camera and no facial emotion recognition), optional sleep and heart rate, time of day,
time driving and driving-behaviour statistics.

Output wellness class: normal | stressed_agitated | fatigued | high_risk. This is NOT a medical or psychological
diagnosis. M11 was trained on SYNTHETIC labels (see its model card); results are simulation-based.

High-risk rule: the class is high_risk when P(high_risk) >= tau, otherwise the arg-max class. tau comes from
ml/models/cara_drv_wellness_rf_v1/decision_threshold.json (chosen on out-of-fold training predictions for >= 80 %
recall; see ml/training/driver/calibrate_wellness_high_risk_threshold.py).

How the result reaches Table II (the rules themselves are unchanged):
  mode "reported"        only the reported mood is used (identical to the frontend prototype).
  mode "reported+model"  the driver counts as Tired     if mood is Tired          or the class is fatigued / high_risk,
                         and as agitated                if mood is Angry/Stressed or the class is stressed_agitated /
                                                                                     high_risk.
                         The model can ADD a warning; it never removes one the driver reported.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from .attribution import explain
from .config import DATA_LABELS, DRIVER_STATES, MODEL_NAMES
from .model_store import load_bundle, load_json
from .telematics import driver_behaviour, trip_summary

MOODS = ("Normal", "Happy", "Tired", "Angry", "Stressed")
DRIVER_MODES = ("reported", "reported+model")
BEHAVIOUR_KEYS = ("harsh_brakes_per_100km", "harsh_accels_per_100km", "speed_std_kmh", "stops_per_km")


@dataclass
class DriverObservation:
    reported_mood: str                           # Normal | Happy | Tired | Angry | Stressed (driver's own input)
    reported_fatigue: float | None = None        # 0-100 self-rating
    hour_of_day: float | None = None             # decimal hour of the day, 0 <= h < 24 (17.5 = 17:30)
    continuous_driving_min: float | None = None
    behaviour: dict | None = None                # BEHAVIOUR_KEYS; or give trip_samples and they are computed
    sleep_hours: float | None = None             # optional
    heart_rate_bpm: float | None = None          # optional (wearable)
    trip_samples: pd.DataFrame | None = None     # raw speed trace of the current trip (timestamp_ms, speed_kmh)
    physiology: dict | None = None               # optional 60-s physiological features for the stress model M12
    notes: list[str] = field(default_factory=list)

    def __post_init__(self):
        if self.reported_mood not in DRIVER_STATES:
            raise ValueError(f"reported_mood must be one of {DRIVER_STATES}")
        if self.behaviour is None and self.trip_samples is not None:
            trip = trip_summary(self.trip_samples)
            if trip["rates_valid"]:
                self.behaviour = driver_behaviour(trip)
                self.notes.append(f"driving behaviour computed from the trip ({trip['distance_km']:.1f} km)")
            else:
                self.notes.append("trip shorter than 0.5 km: driving behaviour not computed yet")

    def model_inputs_missing(self) -> list[str]:
        missing = [k for k in ("reported_fatigue", "hour_of_day", "continuous_driving_min") if getattr(self, k) is None]
        if self.behaviour is None:
            missing.append("behaviour")
        else:
            missing += [k for k in BEHAVIOUR_KEYS if k not in self.behaviour]
        return missing


def wellness_features(obs: DriverObservation, fill: dict) -> dict:
    """Exactly ml/training/driver/train_driver_wellness_rf.features() for one session."""
    if not 0 <= obs.reported_fatigue <= 100:
        raise ValueError("reported_fatigue must be within 0-100")
    if not 0 <= obs.hour_of_day < 24:
        raise ValueError("hour_of_day must be a decimal hour within [0, 24)")
    f = {f"mood_{m.lower()}": int(obs.reported_mood == m) for m in MOODS}
    f["reported_fatigue"] = obs.reported_fatigue
    f["sleep_provided"] = int(obs.sleep_hours is not None)
    f["sleep_hours"] = obs.sleep_hours if obs.sleep_hours is not None else fill["sleep_hours"]
    f["hour_sin"] = math.sin(2 * math.pi * obs.hour_of_day / 24)
    f["hour_cos"] = math.cos(2 * math.pi * obs.hour_of_day / 24)
    f["continuous_driving_min"] = obs.continuous_driving_min
    for k in BEHAVIOUR_KEYS:
        f[k] = obs.behaviour[k]
    f["hr_provided"] = int(obs.heart_rate_bpm is not None)
    f["heart_rate_bpm"] = obs.heart_rate_bpm if obs.heart_rate_bpm is not None else fill["heart_rate_bpm"]
    return f


STRESS_MODEL = "cara_drv_stress_rf_v1"


def physiological_stress(physiology: dict) -> dict:
    """Optional M12 output from a 60-s physiology window and the driver's own rest baseline. INFORMATIONAL ONLY:
    it is shown to the driver but is not an input to the Table II rules (9 training drives, macro-F1 0.57)."""
    b = load_bundle(STRESS_MODEL)
    window, base = physiology.get("window"), physiology.get("baseline")
    if not window or not base:
        raise ValueError("physiology needs 'window' and 'baseline' (rest medians) dicts")
    missing = [c for c in b["raw_columns"] if c not in window or c not in base]
    if missing:
        raise ValueError(f"physiology is missing {missing}")
    f = {f"{c}_delta": window[c] - base[c] for c in b["raw_columns"]}
    f.update({f"{c}_ratio": window[c] / base[c] for c in b["ratio_columns"]})
    proba = b["model"].predict_proba(pd.DataFrame([f])[b["features"]])[0]
    classes = list(b["classes"])
    return {"model": STRESS_MODEL, "data_label": "REAL physiology, 9 drives (PhysioNet drivedb)",
            "stress_level": classes[int(np.argmax(proba))], "probabilities": dict(zip(classes, map(float, proba))),
            "used_in_decision": False,
            "note": "Informational only; not a medical or psychological diagnosis."}


class DriverTwin:
    def __init__(self, mode: str = "reported+model"):
        if mode not in DRIVER_MODES:
            raise ValueError(f"mode must be one of {DRIVER_MODES}")
        self.mode = mode

    def classify(self, obs: DriverObservation) -> dict:
        name = MODEL_NAMES["driver"]
        bundle = load_bundle(name)
        thr = load_json(name, "decision_threshold.json")
        tau = float(thr["tau"])
        X = pd.DataFrame([wellness_features(obs, bundle["fill_values"])])[bundle["features"]]
        proba = bundle["model"].predict_proba(X)[0]
        classes = list(bundle["classes"])
        argmax = classes[int(np.argmax(proba))]
        p_hr = float(proba[classes.index("high_risk")])
        cls = "high_risk" if p_hr >= tau else argmax
        if cls != "high_risk":
            alert = None
        elif argmax == "high_risk":
            alert = "high risk: the most likely class"
        else:
            alert = (f"possible high risk: P(high_risk) {p_hr:.2f} ≥ {tau:.2f}. The threshold is set low on purpose "
                     f"(catches {thr['test_once']['threshold_rule']['high_risk_recall']:.0%} of high-risk sessions in "
                     f"simulation); about {thr['test_once']['threshold_rule']['high_risk_precision']:.0%} of these "
                     "alerts are true high-risk sessions, most others are tired or stressed drivers.")
        return {"alert": alert, "model": name, "data_label": DATA_LABELS[name], "wellness_class": cls, "argmax_class": argmax,
                "probabilities": dict(zip(classes, map(float, proba))), "high_risk_threshold": tau,
                "high_risk_by_threshold": cls == "high_risk" and argmax != "high_risk",
                # the exact feature row the model saw (shown on the Driver Twin screen)
                "inputs": {k: (None if pd.isna(v) else float(v)) for k, v in X.iloc[0].items()},
                # why the model gave the class shown: contributions to that class's probability
                "attribution": explain(bundle["model"], X, f"probability of '{cls}'", "probability",
                                       class_index=classes.index(cls)),
                "disclaimer": "Simulation-trained wellness estimate; not a medical or psychological diagnosis."}

    def assess(self, obs: DriverObservation) -> dict:
        mood = obs.reported_mood
        tired, agitated = mood == "Tired", mood in ("Angry", "Stressed")
        reasons = {"tired": [f"driver {mood}"] if tired else [], "agitated": [f"driver {mood}"] if agitated else []}
        model_out, notes = None, list(obs.notes)
        if self.mode == "reported+model":
            missing = obs.model_inputs_missing()
            if missing:
                notes.append(f"wellness model not used (missing {missing}); reported mood only")
            else:
                model_out = self.classify(obs)
                cls = model_out["wellness_class"]
                why = f"wellness model: {cls} (P={model_out['probabilities'][cls]:.2f})" if cls != "high_risk" else \
                      f"wellness model: high_risk (P={model_out['probabilities']['high_risk']:.2f} ≥ " \
                      f"{model_out['high_risk_threshold']:.2f})"
                if cls in ("fatigued", "high_risk") and not tired:
                    tired = True
                    reasons["tired"].append(why)
                if cls in ("stressed_agitated", "high_risk") and not agitated:
                    agitated = True
                    reasons["agitated"].append(why)
        stress = None
        if obs.physiology is not None:
            stress = physiological_stress(obs.physiology)
        return {"twin": "driver", "mode": self.mode, "physiological_stress": stress, "reported_mood": mood, "tired": tired, "agitated": agitated,
                "impaired": tired or agitated, "reasons": reasons, "wellness_model": model_out,
                "self_reported_inputs": True, "notes": notes}
