"""Digital-twin model-path tests: each twin, fed RAW inputs, must reproduce the predictions its model made on the
held-out test data during training (saved in ml/models/<name>/predictions_test.csv). This proves the twins build
features exactly as training did.

Skipped automatically if the processed datasets or trained models are not present.
Run from the repository root:  python -m unittest discover -s backend/tests -v
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from cara_core import (BrakeInput, CaraAggregator, DirectValue, DriverObservation, DriverTwin,  # noqa: E402
                       EngineInput, EnvironmentObservation, TyreInput, VehicleObservation, VehicleProfile,
                       VehicleTwin)
from cara_core.config import MODELS_DIR, REPO_ROOT  # noqa: E402
from cara_core.vehicle_twin import WINDOW_KEYS  # noqa: E402

PROCESSED = REPO_ROOT / "dataset" / "processed"
HAVE_DATA = (PROCESSED / "engine_cmapss" / "cmapss_test.csv").exists() and \
    (MODELS_DIR / "cara_veh_engine_rul_xgb_v1" / "regime_normaliser.joblib").exists()
FAULT_MODES = {"FD001": 1, "FD002": 1, "FD003": 2, "FD004": 2}


def wear_rows() -> pd.DataFrame:
    df = pd.read_csv(PROCESSED / "synthetic_vehicle_component_wear" / "component_wear_snapshots.csv")
    return df.sort_values(["veh_id", "odometer_km"]).reset_index(drop=True)


def windows_of(rows: pd.DataFrame) -> list[dict]:
    return [{k: r[f"{k}_window"] for k in WINDOW_KEYS} for _, r in rows.iterrows()]


def history_since_replacement(veh: pd.DataFrame, i: int, life_col: str) -> pd.DataFrame:
    """Rows of the current component life up to and including position i (life restarts when the counter drops)."""
    life = (veh[life_col].diff() < 0).cumsum()
    return veh.iloc[: i + 1][life.iloc[: i + 1] == life.iloc[i]]


@unittest.skipUnless(HAVE_DATA, "processed data / trained models not available")
class TestTwinReproducesTrainingPredictions(unittest.TestCase):
    def test_engine_twin_matches_official_test_predictions(self):
        test = pd.read_csv(PROCESSED / "engine_cmapss" / "cmapss_test.csv")
        saved = pd.read_csv(MODELS_DIR / "cara_veh_engine_rul_xgb_v1" / "predictions_test.csv").set_index("engine_id")
        twin, diffs = VehicleTwin(), []
        for eid in saved.index[::7]:                       # 101 of the 707 engines, all four subsets
            subset, unit = eid.split("_")
            h = test[(test["subset"] == subset) & (test["unit"] == int(unit))]
            out = twin.component_health("engine", EngineInput(h, FAULT_MODES[subset]), None)
            diffs.append(abs(out["rul_cycles_capped"] - saved.loc[eid, "predicted_rul_capped"]))
        self.assertLess(max(diffs), 1e-3)

    def _component_parity(self, component: str, model: str, life_col: str, build):
        df = wear_rows()
        saved = pd.read_csv(MODELS_DIR / model / "predictions_test.csv")
        twin, diffs = VehicleTwin(), []
        for veh_id in saved["veh_id"].unique()[::8]:
            veh = df[df["veh_id"] == veh_id].reset_index(drop=True)
            sv = saved[saved["veh_id"] == veh_id].set_index("odometer_km")["predicted"]
            for i in range(0, len(veh), 9):
                r = veh.iloc[i]
                profile = VehicleProfile(r["vehicle_type"], r["vehicle_mass_kg"])
                out = twin.component_health(component, build(r, windows_of(history_since_replacement(veh, i, life_col))),
                                            profile)
                expected = sv.loc[np.isclose(sv.index, r["odometer_km"])].iloc[0]
                diffs.append(abs(np.clip(out["raw_prediction"], -5, 100) - expected))
        self.assertGreater(len(diffs), 50)
        self.assertLess(max(diffs), 1e-6)

    def test_brake_twin_matches_test_predictions(self):
        self._component_parity("brakes", "cara_veh_brake_health_rf_v1", "km_since_pad_replacement",
                               lambda r, w: BrakeInput(r["km_since_pad_replacement"], w))

    def test_tyre_twin_matches_test_predictions(self):
        self._component_parity("tires", "cara_veh_tire_health_rf_v1", "km_since_tyre_replacement",
                               lambda r, w: TyreInput(r["km_since_tyre_replacement"], r["tpms_pressure_psi"],
                                                      r["days_since_tyre_inflation"], w))

    def test_driver_twin_matches_test_probabilities(self):
        sessions = pd.read_csv(PROCESSED / "synthetic_driver_wellness" / "driver_wellness_sessions.csv")
        saved = pd.read_csv(MODELS_DIR / "cara_drv_wellness_rf_v1" / "predictions_test.csv").iloc[::40]
        twin = DriverTwin()
        s = sessions.set_index("session_id").loc[saved["session_id"]]
        for (_, r), (_, p) in zip(s.iterrows(), saved.iterrows()):
            obs = DriverObservation(
                reported_mood=r["reported_mood"], reported_fatigue=r["reported_fatigue"],
                hour_of_day=r["hour_of_day"], continuous_driving_min=r["continuous_driving_min"],
                behaviour={k: r[k] for k in ("harsh_brakes_per_100km", "harsh_accels_per_100km", "speed_std_kmh",
                                             "stops_per_km")},
                sleep_hours=None if pd.isna(r["sleep_hours_reported"]) else r["sleep_hours_reported"],
                heart_rate_bpm=None if pd.isna(r["heart_rate_bpm"]) else r["heart_rate_bpm"])
            out = twin.classify(obs)
            self.assertEqual(out["argmax_class"], p["predicted"])
            for c, v in out["probabilities"].items():
                self.assertAlmostEqual(v, p[f"p_{c}"], places=9)

    def test_battery_twin_on_measured_check(self):
        bundle = __import__("joblib").load(MODELS_DIR / "cara_veh_battery_soh_rf_v1" / "model.joblib")
        out = VehicleTwin().component_health("battery", {f: 1.0 for f in bundle["features"]}, None)
        self.assertTrue(0 <= out["health"] <= 100)
        self.assertEqual(out["model"], "cara_veh_battery_soh_rf_v1")


@unittest.skipUnless(HAVE_DATA, "processed data / trained models not available")
class TestAggregatorEndToEnd(unittest.TestCase):
    def test_snapshot(self):
        tired_driver = DriverObservation(reported_mood="Normal", reported_fatigue=85, hour_of_day=3,
                                         continuous_driving_min=240, sleep_hours=4,
                                         behaviour={"harsh_brakes_per_100km": 4, "harsh_accels_per_100km": 2,
                                                    "speed_std_kmh": 20, "stops_per_km": 0.5})
        vehicle = VehicleObservation(battery=DirectValue(94, "simulated"), engine=DirectValue(98, "simulated"),
                                     brakes=DirectValue(91, "simulated"), tires=DirectValue(95, "simulated"))
        env = EnvironmentObservation("Rain", "Wet", 7.5, traffic_density=0.42)
        snap = CaraAggregator().assess(vehicle, tired_driver, env)
        self.assertEqual(snap["vehicle"]["vhs"], 94.3)
        self.assertEqual(snap["environment"]["ers"], 39.0)   # = frontend "Light Drizzle"
        self.assertTrue(snap["driver"]["tired"])               # reported Normal, but the model flags fatigue
        self.assertEqual(snap["decision"]["recommendation"], "Take Rest")
        reported_only = CaraAggregator("reported").assess(vehicle, tired_driver, env)
        self.assertEqual(reported_only["decision"]["recommendation"], "Safe Driving")


if __name__ == "__main__":
    unittest.main()
