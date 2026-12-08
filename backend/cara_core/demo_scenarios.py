"""Labelled demonstration inputs for the twins, taken from the real public datasets.

Why this exists: CARA is software-only, so there is no car to read from. The engine model is trained on NASA C-MAPSS
(aircraft turbofan simulation, a PROXY) and the battery models on NASA laboratory cells. A passenger car does not
produce those exact inputs, so the demo feeds the twins genuine NASA records instead of invented numbers. Every
result built from these inputs must be shown as a DEMONSTRATION on NASA data, not as a reading from a car; each
function returns a `demo_label` for that purpose, and the true value where it is known, so the UI can show
predicted vs actual.

Needs the processed datasets (python ml/preprocessing/run_all.py).
"""

from __future__ import annotations

import sys
from functools import lru_cache

import pandas as pd

from .config import REPO_ROOT
from .vehicle_twin import BatteryHistory, EngineInput

PROCESSED = REPO_ROOT / "dataset" / "processed"
FAULT_MODES = {"FD001": 1, "FD002": 1, "FD003": 2, "FD004": 2}


@lru_cache(maxsize=1)
def _cmapss_test() -> pd.DataFrame:
    return pd.read_csv(PROCESSED / "engine_cmapss" / "cmapss_test.csv")


@lru_cache(maxsize=1)
def _battery_table() -> pd.DataFrame:
    sys.path.insert(0, str(REPO_ROOT / "ml" / "training"))
    sys.path.insert(0, str(REPO_ROOT / "ml" / "training" / "battery"))
    from battery_features import build_battery_table  # same feature pipeline as M01 training
    return build_battery_table()


def engine_ids() -> list[str]:
    t = _cmapss_test()[["subset", "unit"]].drop_duplicates()
    return [f"{s}_{u:03d}" for s, u in zip(t["subset"], t["unit"])]


def engine_demo(engine_id: str = "FD001_031") -> tuple[EngineInput, dict]:
    """Sensor history of one official NASA C-MAPSS test engine, with its true RUL (cap 125)."""
    subset, unit = engine_id.split("_")
    t = _cmapss_test()
    h = t[(t["subset"] == subset) & (t["unit"] == int(unit))].sort_values("cycle")
    if h.empty:
        raise ValueError(f"unknown engine {engine_id}")
    last = h.iloc[-1]
    return EngineInput(h, FAULT_MODES[subset]), {
        "demo_label": f"DEMONSTRATION: NASA C-MAPSS test engine {engine_id} (aircraft turbofan simulation, "
                      "proxy for engine degradation; not a car engine)",
        "true_rul_capped": float(last["rul_capped"]), "true_health_pct": float(last["rul_capped"]) / 1.25,
        "cycles_observed": int(last["cycle"])}


def battery_cells() -> list[str]:
    return sorted(_battery_table()["cell"].unique())


def battery_demo(cell: str = "RW3", check: int = 20) -> tuple[dict, BatteryHistory, dict]:
    """M01 features at capacity check `check` of a NASA cell, the history up to it (for M03), and the truths."""
    t = _battery_table()
    g = t[t["cell"] == cell].sort_values("reference_index").reset_index(drop=True)
    if g.empty:
        raise ValueError(f"unknown cell {cell}")
    if not 3 <= check < len(g) - 1:
        raise ValueError(f"check must be within 3-{len(g) - 2} for {cell}")
    from .model_store import load_bundle
    from .config import MODEL_NAMES
    feats = {f: float(g.loc[check, f]) for f in load_bundle(MODEL_NAMES["battery"])["features"]}
    history = BatteryHistory(
        checks=[{"soh_pct": float(r.soh_pct), "cumulative_ah_discharged": float(r.cumulative_ah_discharged)}
                for r in g.iloc[: check + 1].itertuples()],
        planned_ah_until_next=float(g.loc[check + 1, "cumulative_ah_discharged"] - g.loc[check, "cumulative_ah_discharged"]))
    return feats, history, {
        "demo_label": f"DEMONSTRATION: NASA Randomized Battery Usage cell {cell}, capacity check {check} "
                      "(laboratory Li-ion cell, not a vehicle pack)",
        "true_soh_pct": float(g.loc[check, "soh_pct"]), "true_next_check_soh_pct": float(g.loc[check + 1, "soh_pct"]),
        "note": "This cell was part of the final model's training data; for unseen-cell accuracy see the "
                "leave-one-cell-out results in ml/MODEL_REGISTRY.md."}


def battery_check_range(cell: str) -> tuple[int, int]:
    """Valid `check` values (inclusive) for battery_demo."""
    n = int((_battery_table()["cell"] == cell).sum())
    return 3, n - 2


def wear_snapshot_count(veh_id: int) -> int:
    return int((_wear()["veh_id"] == veh_id).sum())


def vehicle_trip_demo(index: int = 0) -> tuple[pd.DataFrame, dict]:
    """A real recorded VED trip (speed trace) for the telematics and Driver Twin."""
    t = pd.read_csv(PROCESSED / "vehicle_ved" / "sample_trips_timeseries.csv")
    keys = t[["veh_id", "trip"]].drop_duplicates().reset_index(drop=True)
    veh, trip = keys.loc[index % len(keys)]
    g = t[(t["veh_id"] == veh) & (t["trip"] == trip)]
    return g, {"demo_label": f"REAL recorded trip: VED vehicle {veh}, trip {trip} ({g['vehicle_type'].iloc[0]})"}


@lru_cache(maxsize=1)
def _wear() -> pd.DataFrame:
    df = pd.read_csv(PROCESSED / "synthetic_vehicle_component_wear" / "component_wear_snapshots.csv")
    return df.sort_values(["veh_id", "odometer_km"]).reset_index(drop=True)


def wear_vehicle_ids() -> list[int]:
    return sorted(_wear()["veh_id"].unique().tolist())


def wear_demo(veh_id: int = 10, snapshot: int = 20):
    """Brake and tyre model inputs of one vehicle inspection from the SYNTHETIC wear dataset (real VED driving,
    simulated wear), with the simulator's true health for comparison."""
    from .vehicle_twin import WINDOW_KEYS, BrakeInput, TyreInput, VehicleProfile
    veh = _wear()[_wear()["veh_id"] == veh_id].reset_index(drop=True)
    if veh.empty:
        raise ValueError(f"unknown vehicle {veh_id}")
    if not 0 <= snapshot < len(veh):
        raise ValueError(f"snapshot must be within 0-{len(veh) - 1} for vehicle {veh_id}")

    def since_replacement(life_col):
        life = (veh[life_col].diff() < 0).cumsum()
        rows = veh.iloc[: snapshot + 1][life.iloc[: snapshot + 1] == life.iloc[snapshot]]
        return [{k: float(r[f"{k}_window"]) for k in WINDOW_KEYS} for _, r in rows.iterrows()]

    r = veh.iloc[snapshot]
    profile = VehicleProfile(r["vehicle_type"], float(r["vehicle_mass_kg"]))
    brakes = BrakeInput(float(r["km_since_pad_replacement"]), since_replacement("km_since_pad_replacement"))
    tyres = TyreInput(float(r["km_since_tyre_replacement"]), float(r["tpms_pressure_psi"]),
                      float(r["days_since_tyre_inflation"]), since_replacement("km_since_tyre_replacement"))
    return profile, brakes, tyres, {
        "demo_label": f"SYNTHETIC: simulated wear of VED vehicle {veh_id} ({r['vehicle_type']}) at "
                      f"{r['odometer_km']:,.0f} km, driven by its real recorded trips",
        "true_brake_health_pct": float(r["brake_health_pct"]), "true_tyre_health_pct": float(r["tyre_health_pct"])}
