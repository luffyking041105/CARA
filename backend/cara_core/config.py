"""Constants of the CARA methodology, mirrored 1:1 from the frontend so backend and UI always agree.

Sources (frontend files are the reference implementation of the research draft):
  VHS weights        frontend/src/data/vehicleHealth.js        (draft Eq. 1)
  ERS weights/scores frontend/src/data/environmentPresets.js   (draft Eq. 2)
  Table II           frontend/src/utils/decisionRules.js       (draft Table II, decision rules)
The parity tests in backend/tests/ run the frontend JavaScript and compare results, so a change on one side only
is caught.

The draft states that the ERS weights and the Table II thresholds are DESIGN CHOICES of the prototype, not validated
against real driving. They are used here unchanged.
"""

from __future__ import annotations

import math
import os
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
MODELS_DIR = Path(os.environ.get("CARA_MODELS_DIR", REPO_ROOT / "ml" / "models"))

# --- Vehicle Health Score (draft Eq. 1) -----------------------------------------------------------------------------
COMPONENT_KEYS = ("battery", "brakes", "engine", "tires")
VHS_WEIGHTS = {"battery": 0.25, "brakes": 0.30, "engine": 0.25, "tires": 0.20}

# --- Environmental Risk Score (draft Eq. 2): a weighted scoring system, NOT a trained model --------------------------
ERS_WEIGHTS = {"weather": 0.30, "traffic": 0.25, "road": 0.25, "visibility": 0.20}
WEATHER_SCORES = {"Clear": 0, "Rain": 45, "Fog": 65, "Storm": 90}
ROAD_SCORES = {"Dry": 0, "Wet": 40, "Icy": 90}
VISIBILITY_MAX_KM = 10.0

# --- Decision rules (draft Table II), highest priority first --------------------------------------------------------
TABLE_II = {"brake_critical": 30, "engine_critical": 25, "component_service": 40, "vhs_service": 60,
            "ers_slow_down": 60, "ers_emergency": 85}
PRIORITY_NAMES = {1: "Emergency Alert", 2: "Take Rest", 3: "Slow Down", 4: "Vehicle Service", 5: "Safe Driving"}
RULE_TEXT = {
    1: "(Brake health < 30 or engine health < 25) and (driver Tired, Angry, or Stressed, or ERS ≥ 60); or ERS ≥ 85",
    2: "Driver state is Tired",
    3: "ERS ≥ 60, or driver state is Angry or Stressed",
    4: "VHS < 60, or any component health < 40",
    5: "None of the above",
}
DRIVER_STATES = ("Normal", "Happy", "Tired", "Angry", "Stressed")

# --- Traffic density scale (from I-94 preprocessing: density = volume / P99 hourly volume) ---------------------------
TRAFFIC_P99_VEHICLES_PER_HOUR = 6713.0

# --- Trained models used by the twins (see ml/MODEL_REGISTRY.md) ------------------------------------------------------
MODEL_NAMES = {
    "battery": "cara_veh_battery_soh_rf_v1",
    "engine": "cara_veh_engine_rul_xgb_v1",
    "brakes": "cara_veh_brake_health_rf_v1",
    "tires": "cara_veh_tire_health_rf_v1",
    "driver": "cara_drv_wellness_rf_v1",
}
DATA_LABELS = {  # honesty label reported with every model output
    "cara_veh_battery_soh_rf_v1": "REAL (NASA Li-ion cells, lab)",
    "cara_veh_engine_rul_xgb_v1": "PROXY (NASA C-MAPSS turbofan simulation, not a car engine)",
    "cara_veh_brake_health_rf_v1": "SYNTHETIC labels on real VED driving",
    "cara_veh_tire_health_rf_v1": "SYNTHETIC labels on real VED driving",
    "cara_drv_wellness_rf_v1": "SYNTHETIC labels on real VED driving and drivedb heart rate",
    "cara_drv_stress_rf_v1": "REAL physiology, 9 drives (PhysioNet drivedb), protocol labels",
}


# --- Number helpers identical to frontend/src/utils/numeric.js -------------------------------------------------------
def js_round(x: float) -> float:
    """JavaScript Math.round: halves round towards +infinity (Python's round() uses banker's rounding)."""
    return float(math.floor(x + 0.5))


def round1(x: float) -> float:
    """Display rounding to one decimal, as round1() in numeric.js."""
    return js_round(x * 10) / 10


def snap(x: float) -> float:
    """Remove binary floating-point noise at 1e-9, as snap() in numeric.js. Thresholds compare snapped values."""
    return js_round(x * 1e9) / 1e9


def clamp(x: float, lo: float, hi: float) -> float:
    return min(hi, max(lo, x))
