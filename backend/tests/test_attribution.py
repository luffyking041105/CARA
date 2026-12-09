"""Model explanations (cara_core/attribution.py): every model-based twin result carries an attribution whose parts
add up exactly to the model's own prediction (base value + sum of contributions = prediction).

Skipped automatically if the trained models / processed datasets are not present.
Run from the repository root:  python -m unittest discover -s backend/tests -v
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from cara_core.config import MODELS_DIR, REPO_ROOT  # noqa: E402

HAVE = (MODELS_DIR / "cara_veh_engine_rul_xgb_v1" / "regime_normaliser.joblib").exists() and \
    (REPO_ROOT / "dataset" / "processed").exists()


def check_attribution(tc: unittest.TestCase, a: dict, prediction: float, what: str):
    tc.assertIsNotNone(a, what)
    tc.assertNotEqual(a["method"], "unavailable", f"{what}: {a.get('error')}")
    tc.assertAlmostEqual(a["prediction"], prediction, places=4, msg=what)
    total = a["base_value"] + sum(t["contribution"] for t in a["top"]) + a["other_features"]["contribution"]
    tc.assertAlmostEqual(total, prediction, delta=1e-3, msg=f"{what}: parts do not add up")
    tc.assertLess(abs(a["additivity_error"]), 1e-4, what)
    tc.assertLessEqual(len(a["top"]), 6)
    sizes = [abs(t["contribution"]) for t in a["top"]]
    tc.assertEqual(sizes, sorted(sizes, reverse=True), f"{what}: top features not ordered by size")
    for t in a["top"]:
        tc.assertTrue(t["label"], what)


@unittest.skipUnless(HAVE, "trained models / processed data not available")
class TestAttribution(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from app.main import build_demo_snapshot
        from cara_core.random_scenario import random_scenario
        cls.snapshots = [build_demo_snapshot(**random_scenario(seed)["params"], driver_mode="reported+model")
                         for seed in (42, 7, 99)]

    def test_vehicle_components_add_up(self):
        for snap in self.snapshots:
            for name, comp in snap["vehicle"]["components"].items():
                if comp.get("source") != "model":
                    continue
                check_attribution(self, comp["attribution"], comp["raw_prediction"], name)

    def test_wellness_explains_the_class_shown(self):
        seen = 0
        for snap in self.snapshots:
            wm = snap["driver"]["wellness_model"]
            if wm is None:
                continue
            seen += 1
            cls = wm["wellness_class"]
            check_attribution(self, wm["attribution"], wm["probabilities"][cls], f"wellness {cls}")
            self.assertIn(cls, wm["attribution"]["target"])
        self.assertGreater(seen, 0, "no scenario used the wellness model")

    def test_explanation_failure_never_breaks_assessment(self):
        from cara_core.attribution import explain
        import pandas as pd

        class Broken:
            estimators_ = [object()]

            def decision_path(self, X):
                raise RuntimeError("boom")
        out = explain(Broken(), pd.DataFrame([{"a": 1.0}]), "x", "y")
        self.assertEqual(out["method"], "unavailable")


if __name__ == "__main__":
    unittest.main()
