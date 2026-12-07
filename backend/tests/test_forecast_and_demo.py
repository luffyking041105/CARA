"""Battery forecast (M03), demo scenarios, expected-error reporting and the trip -> driver behaviour path.

Run from the repository root:  python -m unittest discover -s backend/tests -v
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from cara_core import DirectValue, DriverObservation, VehicleObservation, VehicleProfile, VehicleTwin  # noqa: E402
from cara_core import demo_scenarios as demo  # noqa: E402
from cara_core.config import MODELS_DIR, REPO_ROOT  # noqa: E402
from cara_core.vehicle_twin import BatteryHistory, battery_forecast, battery_lstm_input, expected_error  # noqa: E402

HAVE = (MODELS_DIR / "cara_veh_battery_soh_lstm_v1" / "model_seed0.keras").exists() and \
    (REPO_ROOT / "dataset" / "processed" / "battery_soh").exists()
try:
    import tensorflow  # noqa: F401
    HAVE_TF = True
except ImportError:
    HAVE_TF = False


@unittest.skipUnless(HAVE and HAVE_TF, "battery data / LSTM model / TensorFlow not available")
class TestBatteryForecast(unittest.TestCase):
    def test_input_matches_training_windows(self):
        sys.path.insert(0, str(REPO_ROOT / "ml" / "training"))
        sys.path.insert(0, str(REPO_ROOT / "ml" / "training" / "battery"))
        from battery_features import build_battery_table
        from train_battery_soh_lstm import cell_series, windows
        for cell, g in cell_series(build_battery_table()).items():
            X, _, _ = windows(g)
            for i in range(0, len(X), 5):
                h = BatteryHistory(
                    checks=[{"soh_pct": r.soh_pct, "cumulative_ah_discharged": r.cumulative_ah_discharged}
                            for r in g.iloc[: i + 4].itertuples()],
                    planned_ah_until_next=float(g["cumulative_ah_discharged"].iloc[i + 4]
                                                - g["cumulative_ah_discharged"].iloc[i + 3]))
                np.testing.assert_allclose(battery_lstm_input(h)[0], X[i], rtol=1e-6, err_msg=f"{cell} window {i}")

    def test_forecast_from_demo_cell(self):
        # Mean error over many checks (single checks can be measurement anomalies, e.g. RW4 check 21: 76.5 -> 67.6
        # -> 74.2 % within 1.3 Ah, physically implausible). These cells were in the final training data, so this is
        # a pipeline sanity check, not an accuracy claim (accuracy = leave-one-cell-out results in the registry).
        twin, f_err, h_err = VehicleTwin(), [], []
        for check in range(4, 34, 3):
            feats, history, truth = demo.battery_demo("RW4", check)
            out = twin.assess(VehicleObservation(
                battery=feats, battery_history=history, engine=DirectValue(90, "simulated"),
                brakes=DirectValue(90, "simulated"), tires=DirectValue(90, "simulated")))
            f = out["components"]["battery"]["forecast"]
            self.assertEqual(f["ensemble_size"], 5)
            f_err.append(abs(f["next_check_soh_pct"] - truth["true_next_check_soh_pct"]))
            h_err.append(abs(out["components"]["battery"]["health"] - truth["true_soh_pct"]))
        self.assertLess(float(np.mean(f_err)), 3.0)
        self.assertLess(float(np.mean(h_err)), 3.0)

    def test_needs_four_checks(self):
        with self.assertRaises(ValueError):
            battery_forecast(BatteryHistory([{"soh_pct": 100, "cumulative_ah_discharged": 0}], 10))


@unittest.skipUnless((REPO_ROOT / "dataset" / "processed" / "engine_cmapss").exists(), "C-MAPSS data not available")
class TestDemoAndErrors(unittest.TestCase):
    def test_engine_demo(self):
        eng, truth = demo.engine_demo("FD001_031")
        out = VehicleTwin().component_health("engine", eng, None)
        self.assertIn("DEMONSTRATION", truth["demo_label"])
        self.assertLess(abs(out["health"] - truth["true_health_pct"]), 40)
        self.assertAlmostEqual(out["expected_error"], 12.572 / 1.25, places=2)

    def test_ev_flagged_lower_confidence(self):
        ev = expected_error("brakes", VehicleProfile("EV", 1900))
        ice = expected_error("brakes", VehicleProfile("ICE", 1600))
        self.assertEqual((ev["confidence"], ice["confidence"]), ("lower", "normal"))
        self.assertIn("only 3 electric cars", ev["confidence_note"])

    def test_driver_behaviour_from_real_trip(self):
        trip, label = demo.vehicle_trip_demo(0)
        obs = DriverObservation(reported_mood="Normal", reported_fatigue=20, hour_of_day=10.0,
                                continuous_driving_min=20, trip_samples=trip)
        self.assertIsNotNone(obs.behaviour)
        self.assertIn("REAL", label["demo_label"])



@unittest.skipUnless((MODELS_DIR / "cara_drv_stress_rf_v1" / "model.joblib").exists(), "M12 not trained")
class TestStressModel(unittest.TestCase):
    def test_twin_matches_training_features(self):
        import joblib
        import pandas as pd
        sys.path.insert(0, str(REPO_ROOT / "ml" / "training"))
        sys.path.insert(0, str(REPO_ROOT / "ml" / "training" / "driver"))
        from train_driver_stress_rf import RAW, build
        from cara_core.driver_twin import physiological_stress
        X, _, groups, baselines = build()
        bundle = joblib.load(MODELS_DIR / "cara_drv_stress_rf_v1" / "model.joblib")
        w = pd.read_csv(REPO_ROOT / "dataset" / "processed" / "driver_drivedb" / "window_labels.csv")
        w = w[w["segment"].notna() & (w["segment"] != "rest1")].dropna(subset=RAW).reset_index(drop=True)
        for i in range(0, len(w), 37):
            row = w.iloc[i]
            out = physiological_stress({"window": row[RAW].to_dict(), "baseline": baselines[row["record"]]})
            mask = (groups == row["record"]).to_numpy()
            ref = X[mask].iloc[[int(((w["record"] == row["record"]).cumsum() - 1).iloc[i])]]
            expected = bundle["model"].predict_proba(ref[bundle["features"]])[0]
            np.testing.assert_allclose(list(out["probabilities"].values()), expected, rtol=1e-9)
            self.assertFalse(out["used_in_decision"])


if __name__ == "__main__":
    unittest.main()
