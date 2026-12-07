"""Decision engine and ERS tests, including parity with the frontend JavaScript (Table II, Eq. 1, Eq. 2).

Run from the repository root:  python -m unittest discover -s backend/tests -v
"""

from __future__ import annotations

import itertools
import json
import random
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from cara_core.config import round1, snap  # noqa: E402
from cara_core.decision_engine import driver_from_state, evaluate_decision  # noqa: E402
from cara_core.environment_twin import compute_ers, density_from_volume  # noqa: E402
from cara_core.vehicle_twin import compute_vhs  # noqa: E402

RUNNER = Path(__file__).parent / "js_parity" / "run_frontend_rules.mjs"
STATES = ["Normal", "Happy", "Tired", "Angry", "Stressed"]
FE_ERS_KEYS = {"weatherCategory": "weather", "roadCategory": "road", "density": "density", "visibilityKm": "visibility_km"}


def make_cases(n_random: int = 600) -> list[dict]:
    """Boundary values around every Table II threshold, plus random cases."""
    rng = random.Random(2026)
    cases = []
    comp_sets = [
        {"battery": 94, "brakes": 91, "engine": 98, "tires": 95},     # frontend baseline
        {"battery": 94, "brakes": 29.9, "engine": 98, "tires": 95},   # brake critical
        {"battery": 94, "brakes": 30, "engine": 98, "tires": 95},     # brake exactly at threshold
        {"battery": 94, "brakes": 91, "engine": 24.5, "tires": 95},   # engine critical
        {"battery": 94, "brakes": 91, "engine": 25, "tires": 95},
        {"battery": 39.9, "brakes": 91, "engine": 98, "tires": 95},   # component service
        {"battery": 40, "brakes": 91, "engine": 98, "tires": 40},
        {"battery": 60, "brakes": 60, "engine": 60, "tires": 60},     # VHS exactly 60
        {"battery": 59.8, "brakes": 60, "engine": 60, "tires": 60},   # VHS 59.95 (display rounds to 60)
        {"battery": 45, "brakes": 50, "engine": 55, "tires": 45},     # VHS < 60, no component < 40
    ]
    envs = [
        {"weatherCategory": "Clear", "roadCategory": "Dry", "density": 0.31, "visibilityKm": 9.5},
        {"weatherCategory": "Rain", "roadCategory": "Wet", "density": 0.42, "visibilityKm": 7.5},
        {"weatherCategory": "Storm", "roadCategory": "Wet", "density": 0.56, "visibilityKm": 2.8},
        {"weatherCategory": "Fog", "roadCategory": "Wet", "density": 0.38, "visibilityKm": 0.8},
        {"weatherCategory": "Storm", "roadCategory": "Icy", "density": 0.8, "visibilityKm": 2},     # ERS 85.5
        {"weatherCategory": "Storm", "roadCategory": "Icy", "density": 0.6, "visibilityKm": 0.5},   # near 85
        {"weatherCategory": "Fog", "roadCategory": "Icy", "density": 0.2, "visibilityKm": 3},       # near 60
        {"weatherCategory": "Storm", "roadCategory": "Icy", "density": 1.0, "visibilityKm": 0},     # max
        {"weatherCategory": "Clear", "roadCategory": "Dry", "density": 0.0, "visibilityKm": 12},    # min, clipped
    ]
    for comps, env, state in itertools.product(comp_sets, envs, STATES):
        cases.append({"components": comps, "driverState": state, "env": env})
    for _ in range(n_random):
        cases.append({
            "components": {k: rng.choice([rng.randint(0, 100), round(rng.uniform(0, 100), 1)])
                           for k in ("battery", "brakes", "engine", "tires")},
            "driverState": rng.choice(STATES),
            "env": {"weatherCategory": rng.choice(["Clear", "Rain", "Fog", "Storm"]),
                    "roadCategory": rng.choice(["Dry", "Wet", "Icy"]), "density": round(rng.random(), 2),
                    "visibilityKm": round(rng.uniform(0, 11), 1)},
        })
    return cases


def python_result(c: dict) -> dict:
    env = compute_ers(**{FE_ERS_KEYS[k]: v for k, v in c["env"].items()})
    d = evaluate_decision(c["components"], driver_from_state(c["driverState"]), env["ers_exact"])
    return {"ersExact": env["ers_exact"], "ers": env["ers"], "vhsExact": d["inputs"]["vhs_exact"],
            "priority": d["priority"], "because": d["because"]}


class TestTableIIExamples(unittest.TestCase):
    def check(self, comps, state, ers, priority):
        self.assertEqual(evaluate_decision(comps, driver_from_state(state), ers)["priority"], priority)

    def test_rules(self):
        ok = {"battery": 94, "brakes": 91, "engine": 98, "tires": 95}
        self.check(ok, "Normal", 20, 5)
        self.check(ok, "Tired", 20, 2)
        self.check(ok, "Angry", 20, 3)
        self.check(ok, "Normal", 60, 3)
        self.check(ok, "Normal", 85, 1)
        self.check({**ok, "brakes": 29}, "Normal", 20, 4)     # critical brake alone -> service, not emergency
        self.check({**ok, "brakes": 29}, "Stressed", 20, 1)   # critical brake + impaired driver
        self.check({**ok, "brakes": 29}, "Normal", 60, 1)     # critical brake + ERS >= 60
        self.check({**ok, "tires": 39}, "Happy", 20, 4)
        self.check({**ok, "tires": 39}, "Tired", 20, 2)       # Take Rest outranks Vehicle Service

    def test_model_adds_driver_warning_only(self):
        ok = {"battery": 94, "brakes": 91, "engine": 98, "tires": 95}
        d = {"reported_mood": "Normal", "tired": True, "agitated": False,
             "reasons": {"tired": ["wellness model: fatigued (P=0.71)"], "agitated": []}}
        r = evaluate_decision(ok, d, 20)
        self.assertEqual((r["priority"], r["because"]), (2, "wellness model: fatigued (P=0.71)"))


class TestFormulas(unittest.TestCase):
    def test_vhs_baseline(self):
        self.assertEqual(round1(compute_vhs({"battery": 94, "brakes": 91, "engine": 98, "tires": 95})), 94.3)

    def test_ers_icy_storm(self):
        self.assertEqual(compute_ers("Storm", "Icy", 0.8, 2)["ers_exact"], 85.5)

    def test_ers_validation(self):
        with self.assertRaises(ValueError):
            compute_ers("Snow", "Dry", 0.5, 5)
        with self.assertRaises(ValueError):
            compute_ers("Clear", "Dry", 1.5, 5)

    def test_density_from_volume(self):
        self.assertAlmostEqual(density_from_volume(6713), 1.0)
        self.assertEqual(density_from_volume(20000), 1.0)

    def test_snap_and_js_rounding(self):
        self.assertEqual(snap(0.1 + 0.2), 0.3)
        self.assertEqual(round1(0.25), 0.3)   # JavaScript rounds halves up; Python round() would give 0.2


@unittest.skipUnless(shutil.which("node"), "Node.js not installed: frontend parity not checked")
class TestFrontendParity(unittest.TestCase):
    def test_python_matches_frontend(self):
        cases = make_cases()
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp) / "cases.json"
            f.write_text(json.dumps(cases), encoding="utf-8")
            run = subprocess.run(["node", str(RUNNER), str(f)], capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(run.returncode, 0, run.stderr)
        js = json.loads(run.stdout)
        self.assertEqual(len(js), len(cases))
        mismatches = []
        for c, j in zip(cases, js):
            p = python_result(c)
            if (p["priority"], p["because"], p["ers"]) != (j["priority"], j["because"], j["ers"]) \
                    or abs(p["ersExact"] - j["ersExact"]) > 1e-9 or abs(p["vhsExact"] - j["vhsExact"]) > 1e-9:
                mismatches.append((c, p, j))
        self.assertEqual(mismatches, [], f"{len(mismatches)} of {len(cases)} cases differ; first: {mismatches[:1]}")
        print(f"\n  frontend parity: {len(cases)} cases identical", file=sys.stderr)


if __name__ == "__main__":
    unittest.main()
