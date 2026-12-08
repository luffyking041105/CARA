"""Conversation layer and random scenario tests, with a stand-in LLM (no Ollama needed).

They check that:
- the chat can never change or contradict the rule decision;
- emergencies and self-reported moods are handled by fixed rules;
- random scenarios are repeatable and always valid.

Run from the repository root:  python -m unittest discover -s backend/tests -v
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.testclient import TestClient  # noqa: E402

from app.conversation import (EMERGENCY_REPLY, Conversation, check_chat, detect_emergency,  # noqa: E402
                              detect_self_report)
from app.main import app  # noqa: E402
from cara_core.random_scenario import random_scenario  # noqa: E402

FACTS = {"recommendation": "Vehicle Service", "priority": 4,
         "because": ["VHS 54.3 < 60", "engine / powertrain health 7.9 < 40"], "vhs": 54.3,
         "component_health": {"battery": 77.6, "brakes": 55.6, "engine": 7.9, "tires": 81.3},
         "component_sources": {"battery": "m", "brakes": "m", "engine": "m", "tires": "m"},
         "driver_reported_mood": "Normal", "driver_model_class": "normal", "ers": 39.0,
         "environment_inputs": {"weather": "Rain", "road": "Wet", "traffic_density": 0.42, "visibility_km": 7.5}}


def said(text):
    return [{"role": "user", "content": text}]


def fixed(text):
    return Conversation(lambda system, user: text, "fake-llm")


class TestFixedRules(unittest.TestCase):
    def test_self_report_moods(self):
        cases = {"I'm so sleepy today": "Tired", "honestly I'm exhausted": "Tired", "this traffic makes me furious":
                 "Angry", "I feel really stressed": "Stressed", "I'm in a great mood!": "Happy", "I'm fine thanks":
                 "Normal"}
        for text, mood in cases.items():
            self.assertEqual(detect_self_report(text)["mood"], mood, text)

    def test_negated_and_unrelated_text_is_ignored(self):
        for text in ("I'm not tired at all", "I am no longer stressed", "what's the weather like?", "play some music",
                     "the attention span thing"):
            r = detect_self_report(text)
            self.assertTrue(r is None or r["mood"] == "Normal", text)

    def test_emergency_words(self):
        self.assertTrue(detect_emergency("I have chest pain"))
        self.assertTrue(detect_emergency("I think I'm going to faint"))
        self.assertFalse(detect_emergency("let's grab a coffee"))


class TestChatChecks(unittest.TestCase):
    def test_friendly_reply_passes(self):
        self.assertTrue(check_chat("Ha, good choice! A coffee stop sounds lovely.", FACTS, said("coffee?"))["passed"])

    def test_other_advice_is_blocked(self):
        for text in ("You should slow down a bit.", "Maybe take a break soon.", "All clear, safe driving!"):
            self.assertFalse(check_chat(text, FACTS, said("hi"))["passed"], text)

    def test_decided_advice_may_be_named(self):
        self.assertTrue(check_chat("Remember, I'd book a service soon.", FACTS, said("hi"))["passed"])

    def test_no_advice_before_an_assessment(self):
        self.assertFalse(check_chat("You should slow down.", None, said("hi"))["passed"])

    def test_invented_numbers_blocked_but_drivers_numbers_allowed(self):
        self.assertFalse(check_chat("Your engine is at 63 percent.", FACTS, said("hi"))["passed"])
        self.assertTrue(check_chat("2 hours is a long drive!", FACTS, said("I've driven 2 hours"))["passed"])

    def test_medical_wording_blocked(self):
        self.assertFalse(check_chat("That sounds like anxiety, maybe see a doctor.", FACTS, said("hi"))["passed"])
        self.assertFalse(check_chat("My diagnosis: you're fine.", FACTS, said("hi"))["passed"])

    def test_refusing_to_diagnose_is_allowed(self):
        for text in ("I can't diagnose anything, buddy, I'm just here for the drive.",
                     "I'm not a doctor, buddy, I'm only here for the drive.",
                     "I don't have any information about your sleep habits or any kind of medical diagnosis.",
                     "I'm not here to provide medical advice, just good company."):
            self.assertTrue(check_chat(text, FACTS, said("am I ill?"))["passed"], text)
        self.assertFalse(check_chat("You should see a doctor about that.", FACTS, said("am I ill?"))["passed"])

    def test_claims_about_the_drivers_body_blocked(self):
        self.assertFalse(check_chat("Your body's telling me you're worn out.", FACTS, said("hi"))["passed"])

    def test_soft_caution_counts_as_other_advice(self):
        safe = {**FACTS, "recommendation": "Safe Driving"}
        self.assertFalse(check_chat("Roads look slippery, let's take it easy.", safe, said("hi"))["passed"])


class TestConversation(unittest.TestCase):
    def test_chat_reply_from_llm(self):
        r = fixed("Sounds like a fun trip! Where are we heading?").chat(said("hey buddy"), FACTS)
        self.assertEqual(r["source"], "llm")

    def test_bad_reply_replaced_and_keeps_decision(self):
        r = fixed("Nah, you're fine, safe driving!").chat(said("is the car ok?"), FACTS)
        self.assertEqual(r["source"], "template")
        self.assertIn('"Vehicle Service"', r["reply"])

    def test_emergency_never_reaches_llm(self):
        def boom(system, user):
            raise AssertionError("LLM must not be called")
        r = Conversation(boom, "x").chat(said("I have chest pain"), FACTS)
        self.assertEqual((r["reply"], r["source"]), (EMERGENCY_REPLY, "safety_template"))

    def test_self_report_asks_for_reassessment(self):
        r = fixed("unused").chat(said("I'm really sleepy"), FACTS)
        self.assertEqual(r["action"], "reassess")
        self.assertEqual(r["self_report"]["mood"], "Tired")

    def test_same_mood_does_not_reassess(self):
        r = fixed("Glad to hear it!").chat(said("I'm fine"), FACTS)
        self.assertNotIn("action", r)

    def test_briefing_must_state_decision(self):
        good = fixed('My advice right now is "Vehicle Service". The engine health is 7.9, so get it checked soon.')
        self.assertEqual(good.briefing(FACTS)["source"], "llm")
        bad = fixed("My advice right now is to relax, everything is fine.").briefing(FACTS)
        self.assertEqual(bad["source"], "template")
        self.assertIn('"Vehicle Service"', bad["reply"])

    def test_llm_down_gives_fixed_reply(self):
        def down(system, user):
            raise ConnectionError("no ollama")
        self.assertEqual(Conversation(down, "x").chat(said("hello"), FACTS)["source"], "template")
        self.assertEqual(Conversation(None, None).briefing(FACTS)["source"], "template")


class TestRandomScenario(unittest.TestCase):
    def test_same_seed_same_scenario(self):
        self.assertEqual(random_scenario(42), random_scenario(42))
        self.assertNotEqual(random_scenario(42)["params"], random_scenario(43)["params"])

    def test_new_seed_when_omitted(self):
        self.assertGreaterEqual(random_scenario()["seed"], 1)


class TestApi(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ctx = TestClient(app)
        cls.client = cls.ctx.__enter__()
        cls.original = app.state.conversation

    @classmethod
    def tearDownClass(cls):
        app.state.conversation = cls.original
        cls.ctx.__exit__(None, None, None)

    def test_random_scenarios_run_end_to_end(self):
        """Many seeds: every scenario must be valid for the models and the decision engine."""
        seen = set()
        for seed in range(1, 41):
            r = self.client.get("/demo/random", params={"seed": seed})
            self.assertEqual(r.status_code, 200, (seed, r.text[:300]))
            j = r.json()
            self.assertEqual(j["scenario"]["seed"], seed)
            self.assertIn("RANDOM TEST SCENARIO", j["scenario"]["label"])
            seen.add(j["decision"]["recommendation"])
        self.assertGreaterEqual(len(seen), 3, f"too little variety: {seen}")

    def test_reported_mood_overrides_random_mood(self):
        j = self.client.get("/demo/random", params={"seed": 5, "reported_mood": "Tired"}).json()
        self.assertEqual(j["driver"]["reported_mood"], "Tired")
        self.assertEqual(j["scenario"]["mood_source"], "reported by the driver in the conversation")

    def test_chat_endpoint(self):
        app.state.conversation = fixed("Hey! Good to have you on board.")
        r = self.client.post("/chat", json={"messages": said("hello"), "facts": FACTS})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["source"], "llm")
        self.assertEqual(self.client.post("/chat", json={"mode": "briefing"}).status_code, 422)
        self.assertEqual(self.client.post("/chat", json={"messages": []}).status_code, 422)


if __name__ == "__main__":
    unittest.main()
