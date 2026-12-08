"""Voice-guide focus rules: which screen and part CARA shows. Fixed rules on the facts, never the LLM.

Run from the repository root:  python -m unittest discover -s backend/tests -v
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.conversation import Conversation  # noqa: E402
from app.focus import briefing_focus, detect_topic, focus_for, topic_reply  # noqa: E402

FACTS = {"recommendation": "Vehicle Service", "priority": 4,
         "because": ["VHS 54.3 < 60", "engine / powertrain health 7.9 < 40"], "vhs": 54.3,
         "component_health": {"battery": 77.6, "brakes": 55.6, "engine": 7.9, "tires": 81.3},
         "component_sources": {"battery": "m", "brakes": "m", "engine": "m", "tires": "m"},
         "driver_reported_mood": "Normal", "driver_model_class": "normal", "ers": 39.0,
         "environment_inputs": {"weather": "Rain", "road": "Wet", "traffic_density": 0.42, "visibility_km": 7.5}}


def facts(**kw):
    return {**FACTS, **kw}


class TestTopics(unittest.TestCase):
    def test_questions_map_to_parts(self):
        cases = {"How is the engine health?": "vehicle.engine", "what about my battery": "vehicle.battery",
                 "are the brakes ok": "vehicle.brakes", "check the tyres": "vehicle.tires",
                 "how's the weather": "environment.weather", "is the road slippery?": "environment.road",
                 "how is the traffic": "environment.traffic", "what's my heart rate": "driver.heart",
                 "how is the car doing": "vehicle.overall", "why that advice?": "decision",
                 "show me the overview": "overview", "how am I doing": "driver.wellness"}
        for text, target in cases.items():
            self.assertEqual(detect_topic(text), target, text)

    def test_whole_words_only_and_no_topic(self):
        self.assertIsNone(detect_topic("tell me a joke"))
        self.assertIsNone(detect_topic("I love cartoons"))      # "car" inside a word is not a topic

    def test_problem_only_from_thresholds(self):
        self.assertTrue(focus_for("vehicle.engine", FACTS)["problem"])       # 7.9 < 40
        self.assertFalse(focus_for("vehicle.battery", FACTS)["problem"])     # 77.6
        self.assertFalse(focus_for("environment.road", FACTS)["problem"])    # ERS 39 < 60
        self.assertTrue(focus_for("environment.road", facts(ers=72.0))["problem"])
        self.assertEqual(focus_for("vehicle.engine", FACTS)["screen"], "vehicle")
        self.assertEqual(focus_for("decision", FACTS)["screen"], "overview")


class TestBriefingFocus(unittest.TestCase):
    def test_points_at_the_cause_of_the_advice(self):
        self.assertEqual(briefing_focus(FACTS)["target"], "vehicle.engine")
        self.assertEqual(briefing_focus(facts(recommendation="Take Rest", priority=2))["target"], "driver.wellness")
        self.assertEqual(briefing_focus(facts(recommendation="Slow Down", priority=3, ers=70.0))["target"],
                         "environment.ers")
        self.assertEqual(briefing_focus(facts(recommendation="Emergency Alert", priority=1, ers=90.0))["target"],
                         "environment.ers")
        self.assertEqual(briefing_focus(facts(recommendation="Emergency Alert", priority=1,
                                              component_health={**FACTS["component_health"], "brakes": 20.0}))
                         ["target"], "vehicle.brakes")

    def test_nothing_highlighted_for_safe_driving(self):
        self.assertIsNone(briefing_focus(facts(recommendation="Safe Driving", priority=5)))
        self.assertIsNone(briefing_focus(None))


class TestConversationFocus(unittest.TestCase):
    def test_chat_reply_carries_focus(self):
        r = Conversation(lambda s, u: "Have a look at the screen, the engine is at 7.9.", "fake").chat(
            [{"role": "user", "content": "how is the engine?"}], FACTS)
        self.assertEqual(r["source"], "llm")
        self.assertEqual(r["focus"]["target"], "vehicle.engine")

    def test_topic_fallback_is_factual(self):
        def down(s, u):
            raise ConnectionError("no ollama")
        r = Conversation(down, "x").chat([{"role": "user", "content": "how is the engine?"}], FACTS)
        self.assertEqual(r["source"], "template")
        self.assertIn("7.9", r["reply"])
        self.assertIn("Vehicle Service", r["reply"])

    def test_briefing_carries_focus(self):
        self.assertEqual(Conversation(None, None).briefing(FACTS)["focus"]["target"], "vehicle.engine")

    def test_topic_replies_for_every_target(self):
        from app.focus import LABEL
        for t in LABEL:
            self.assertTrue(topic_reply(focus_for(t, FACTS), FACTS))


if __name__ == "__main__":
    unittest.main()
