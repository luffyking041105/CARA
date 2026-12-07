"""Explanation layer tests with a stand-in LLM (no Ollama needed). They check that the LLM can only re-word:
any text that changes the recommendation, invents numbers or uses medical wording is replaced by the template.

Run from the repository root:  python -m unittest discover -s backend/tests -v
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.testclient import TestClient  # noqa: E402

from app.explainer import Explainer, check_text, clean_text, template_text, user_prompt  # noqa: E402
from app.main import app  # noqa: E402

FACTS = {"recommendation": "Vehicle Service", "priority": 4,
         "because": ["VHS 54.3 < 60", "engine / powertrain health 7.9 < 40"], "vhs": 54.3,
         "component_health": {"battery": 77.6, "brakes": 55.6, "engine": 7.9, "tires": 81.3},
         "component_sources": {"battery": "m", "brakes": "m", "engine": "m", "tires": "m"},
         "driver_reported_mood": "Normal", "driver_model_class": "normal", "ers": 39.0,
         "environment_inputs": {"weather": "Rain", "road": "Wet", "traffic_density": 0.42, "visibility_km": 7.5},
         "instructions_for_llm": "Explain ..."}

GOOD = ('CARA recommends "Vehicle Service". The engine health is very low at 7.9, below the limit of 40, '
        "and the overall vehicle health score is 54.3, under 60. Please have the car checked soon.")


def fixed(text):
    return Explainer(lambda system, user: text, "fake-llm")


class TestChecks(unittest.TestCase):
    def test_good_text_passes(self):
        self.assertTrue(check_text(GOOD, FACTS)["passed"])

    def test_rounded_number_is_accepted(self):
        self.assertTrue(check_text('CARA recommends "Vehicle Service": engine health is about 8.', FACTS)["passed"])

    def test_missing_recommendation(self):
        r = check_text("The engine health is 7.9. Get it checked.", FACTS)
        self.assertFalse(r["passed"])

    def test_other_recommendation(self):
        r = check_text('CARA recommends "Vehicle Service", but you should also Take Rest.', FACTS)
        self.assertIn("Take Rest", " ".join(r["failures"]))

    def test_invented_number(self):
        r = check_text('CARA recommends "Vehicle Service" because the engine is at 12.5 and brakes at 30.', FACTS)
        self.assertIn("12.5", " ".join(r["failures"]))

    def test_medical_wording(self):
        r = check_text('CARA recommends "Vehicle Service". You may have anxiety; see a doctor.', FACTS)
        self.assertFalse(r["passed"])

    def test_banned_words_match_word_starts_only(self):
        ok = 'CARA recommends "Vehicle Service". The Environmental Risk Score (ERS) is 39.0.'
        self.assertTrue(check_text(ok, FACTS)["passed"])
        bad = 'CARA recommends "Vehicle Service". Your mental state and emotional distress matter.'
        self.assertIn("distress", " ".join(check_text(bad, FACTS)["failures"]))

    def test_wrong_term_meaning(self):
        bad = 'CARA recommends "Vehicle Service". Your Engine Readiness Score (ERS) is 39.0.'
        self.assertIn("wrong meaning", " ".join(check_text(bad, FACTS)["failures"]))
        ok = 'CARA recommends "Vehicle Service". Your Vehicle Health Score (VHS) is 54.3, under 60.'
        self.assertTrue(check_text(ok, FACTS)["passed"])

    def test_preamble_and_quotes_removed(self):
        raw = 'Here\'s a friendly explanation for the driver:\n\n"CARA recommends Vehicle Service now."'
        self.assertEqual(clean_text(raw), "CARA recommends Vehicle Service now.")
        self.assertEqual(clean_text('CARA recommends "Take Rest". Rest.'), 'CARA recommends "Take Rest". Rest.')

    def test_template_is_always_valid(self):
        for rec, pr in [("Emergency Alert", 1), ("Take Rest", 2), ("Slow Down", 3), ("Safe Driving", 5)]:
            f = {**FACTS, "recommendation": rec, "priority": pr}
            self.assertTrue(check_text(template_text(f), f)["passed"], rec)

    def test_prompt_excludes_instructions_field_and_states_outcome(self):
        p = user_prompt(FACTS)
        self.assertNotIn("instructions_for_llm", p)
        self.assertIn('"Vehicle Service"', p)


class TestExplainer(unittest.TestCase):
    def test_llm_text_used_when_valid(self):
        r = fixed(GOOD).explain(FACTS)
        self.assertEqual((r["source"], r["text"], r["model"]), ("llm", GOOD, "fake-llm"))

    def test_rejected_text_falls_back(self):
        r = fixed('CARA recommends "Safe Driving".').explain(FACTS)
        self.assertEqual(r["source"], "template")
        self.assertIn('"Vehicle Service"', r["text"])
        self.assertEqual(r["fallback_reason"], "LLM text failed checks")

    def test_llm_down_falls_back(self):
        def down(system, user):
            raise ConnectionError("refused")
        r = Explainer(down, "fake-llm").explain(FACTS)
        self.assertEqual((r["source"], r["fallback_reason"]), ("template", "LLM unavailable (ConnectionError)"))

    def test_disabled(self):
        self.assertEqual(Explainer(None, None).explain(FACTS)["source"], "template")


class TestApiExplain(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ctx = TestClient(app)
        cls.client = cls.ctx.__enter__()
        cls.original = app.state.explainer

    @classmethod
    def tearDownClass(cls):
        app.state.explainer = cls.original
        cls.ctx.__exit__(None, None, None)

    def test_explain_endpoint(self):
        app.state.explainer = fixed(GOOD)
        r = self.client.post("/explain", json=FACTS)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["explanation"]["source"], "llm")

    def test_explain_endpoint_rejects_unknown_recommendation(self):
        self.assertEqual(self.client.post("/explain", json={**FACTS, "recommendation": "Drive Faster"}).status_code,
                         422)

    def test_assess_with_explain_keeps_decision(self):
        app.state.explainer = fixed('CARA recommends "Safe Driving". All good!')      # tries to change outcome
        body = {"vehicle": {k: {"health": v, "source": "simulated"}
                            for k, v in {"battery": 94, "brakes": 91, "engine": 98, "tires": 95}.items()},
                "driver": {"reported_mood": "Tired"},
                "environment": {"weather": "Rain", "road": "Wet", "traffic_density": 0.42, "visibility_km": 7.5},
                "driver_mode": "reported"}
        j = self.client.post("/assess", params={"explain": True}, json=body).json()
        self.assertEqual(j["decision"]["recommendation"], "Take Rest")
        self.assertEqual(j["explanation"]["source"], "template")
        self.assertIn('"Take Rest"', j["explanation"]["text"])
        self.assertNotIn("explanation", self.client.post("/assess", json=body).json())


if __name__ == "__main__":
    unittest.main()
