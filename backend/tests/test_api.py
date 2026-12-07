"""API tests: valid requests, rejected invalid input, frontend parity through HTTP, and the full demo snapshot.

Run from the repository root:  python -m unittest discover -s backend/tests -v
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402
from cara_core.config import MODELS_DIR, REPO_ROOT  # noqa: E402

HAVE_MODELS = (MODELS_DIR / "cara_drv_wellness_rf_v1" / "model.joblib").exists()
HAVE_DATA = (REPO_ROOT / "dataset" / "processed" / "engine_cmapss").exists()
BASE = {"battery": 94, "brakes": 91, "engine": 98, "tires": 95}


class TestApi(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ctx = TestClient(app)
        cls.client = cls.ctx.__enter__()          # runs start-up (model preloading)

    @classmethod
    def tearDownClass(cls):
        cls.ctx.__exit__(None, None, None)

    def test_health(self):
        r = self.client.get("/health")
        self.assertEqual(r.status_code, 200)
        if HAVE_MODELS:
            self.assertEqual(r.json()["status"], "ok", r.json())

    def test_ers_matches_frontend_preset(self):
        r = self.client.post("/environment/ers", json={"weather": "Storm", "road": "Icy", "traffic_density": 0.8,
                                                        "visibility_km": 2})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["ers_exact"], 85.5)              # the frontend's "Icy Storm"

    def test_ers_from_volume(self):
        r = self.client.post("/environment/ers", json={"weather": "Clear", "road": "Dry", "traffic_volume_vph": 6713,
                                                        "visibility_km": 10})
        self.assertEqual(r.json()["inputs"]["traffic_density"], 1.0)

    def test_invalid_inputs_rejected(self):
        bad = [
            ("/environment/ers", {"weather": "Snow", "road": "Dry", "traffic_density": 0.5, "visibility_km": 5}),
            ("/environment/ers", {"weather": "Clear", "road": "Dry", "traffic_density": 1.5, "visibility_km": 5}),
            ("/environment/ers", {"weather": "Clear", "road": "Dry", "visibility_km": 5}),       # no traffic value
            ("/decision", {"components": {**BASE, "brakes": 130}, "driver_state": "Normal", "ers": 10}),
            ("/decision", {"components": {"battery": 90}, "driver_state": "Normal", "ers": 10}),
            ("/decision", {"components": BASE, "driver_state": "Sleepy", "ers": 10}),
            ("/driver/assess", {"reported_mood": "Normal", "hour_of_day": 25}),
            ("/decision", {"components": BASE, "driver_state": "Normal", "ers": 10, "extra": 1}),  # unknown field
        ]
        for path, body in bad:
            self.assertEqual(self.client.post(path, json=body).status_code, 422, f"{path} accepted {body}")

    def test_decision_rules(self):
        cases = [(BASE, "Normal", 20, "Safe Driving"), (BASE, "Tired", 20, "Take Rest"),
                 (BASE, "Angry", 20, "Slow Down"), (BASE, "Normal", 85, "Emergency Alert"),
                 ({**BASE, "brakes": 29}, "Stressed", 20, "Emergency Alert"), ({**BASE, "tires": 39}, "Happy", 20,
                                                                              "Vehicle Service")]
        for comps, state, ers, expected in cases:
            r = self.client.post("/decision", json={"components": comps, "driver_state": state, "ers": ers})
            self.assertEqual(r.json()["recommendation"], expected)
            self.assertTrue(r.json()["advisory_only"])

    def test_driver_reported_only_without_model_inputs(self):
        r = self.client.post("/driver/assess", json={"reported_mood": "Tired"})
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.json()["tired"])
        self.assertIn("wellness model not used", " ".join(r.json()["notes"]))

    def test_vehicle_direct_values(self):
        body = {k: {"health": v, "source": "simulated"} for k, v in BASE.items()}
        r = self.client.post("/vehicle/assess", json=body)
        self.assertEqual(r.json()["vhs"], 94.3)
        self.assertEqual(r.json()["components"]["brakes"]["source"], "simulated")

    def test_wear_model_needs_profile(self):
        w = {"braking_energy_mj_per_100km": 30, "harsh_brakes_per_100km": 3, "harsh_accels_per_100km": 1,
             "stops_per_km": 0.5, "highway_share": 0.3, "mean_pressure_deviation_pct": -3, "mean_ambient_temp_c": 10}
        body = {"battery": {"health": 90}, "engine": {"health": 90}, "tires": {"health": 90},
                "brakes": {"km_since_pad_replacement": 20000, "windows_since_replacement": [w]}}
        self.assertEqual(self.client.post("/vehicle/assess", json=body).status_code, 422)
        if HAVE_MODELS:
            body["profile"] = {"vehicle_type": "EV", "mass_kg": 1900}
            r = self.client.post("/vehicle/assess", json=body)
            self.assertEqual(r.status_code, 200, r.text)
            self.assertEqual(r.json()["components"]["brakes"]["confidence"], "lower")

    @unittest.skipUnless(HAVE_MODELS, "trained models not available")
    def test_full_assessment(self):
        body = {"vehicle": {k: {"health": v, "source": "simulated"} for k, v in BASE.items()},
                "driver": {"reported_mood": "Normal", "reported_fatigue": 85, "hour_of_day": 3.0,
                           "continuous_driving_min": 240, "sleep_hours": 4,
                           "behaviour": {"harsh_brakes_per_100km": 4, "harsh_accels_per_100km": 2, "speed_std_kmh": 20,
                                         "stops_per_km": 0.5}},
                "environment": {"weather": "Rain", "road": "Wet", "traffic_density": 0.42, "visibility_km": 7.5}}
        r = self.client.post("/assess", json=body)
        self.assertEqual(r.status_code, 200, r.text)
        j = r.json()
        self.assertEqual(j["decision"]["recommendation"], "Take Rest")
        self.assertIn("instructions_for_llm", j["explanation_facts"])
        self.assertIn("disclaimer", j)
        body["driver_mode"] = "reported"
        self.assertEqual(self.client.post("/assess", json=body).json()["decision"]["recommendation"], "Safe Driving")

    @unittest.skipUnless(HAVE_MODELS and HAVE_DATA, "models / processed data not available")
    def test_demo_snapshot(self):
        r = self.client.get("/demo/snapshot", params={"reported_mood": "Normal"})
        self.assertEqual(r.status_code, 200, r.text)
        j = r.json()
        self.assertIn("DEMONSTRATION", j["demo"]["engine"]["demo_label"])
        self.assertIn("SYNTHETIC", j["demo"]["brakes_and_tires"]["demo_label"])
        self.assertIn("forecast", j["vehicle"]["components"]["battery"])
        self.assertEqual(set(j["vehicle"]["components"]), {"battery", "brakes", "engine", "tires"})
        self.assertEqual(self.client.get("/demo/snapshot", params={"engine_id": "FD009_001"}).status_code, 422)

    def test_models_catalogue(self):
        r = self.client.get("/models")
        self.assertEqual(r.status_code, 200)
        if HAVE_MODELS:
            self.assertGreaterEqual(len(r.json()), 13)


if __name__ == "__main__":
    unittest.main()
