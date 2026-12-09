"""Where CARA's voice guide should look: which screen to open and which part to highlight.

Decided by FIXED RULES, never by the LLM:
  * detect_topic(text)        -> what the driver asked about (keyword list), e.g. "how is the engine?" -> vehicle.engine
  * focus_for(target, facts)  -> the screen plus whether that part has a problem, judged only from the assessment facts
                                 with the Table II thresholds
  * briefing_focus(facts)     -> the part behind the decided recommendation (None for Safe Driving: nothing to show)

The frontend opens the screen and highlights the element marked data-cara-focus="<target>".
topic_reply() is a fixed, factual answer used when the LLM is unavailable or its reply fails the checks.
"""

from __future__ import annotations

import re

# Table II thresholds (same values as cara_core.decision_engine.TABLE_II)
COMPONENT_SERVICE, BRAKE_CRITICAL, ENGINE_CRITICAL = 40, 30, 25
VHS_SERVICE, ERS_SLOW_DOWN, ERS_EMERGENCY = 60, 60, 85

SCREEN = {"vehicle": "vehicle", "driver": "driver", "environment": "environment", "decision": "overview",
          "overview": "overview"}

LABEL = {
    "vehicle.battery": "battery", "vehicle.engine": "engine", "vehicle.brakes": "brakes", "vehicle.tires": "tyres",
    "vehicle.overall": "overall vehicle health", "driver.wellness": "driver wellness", "driver.heart": "heart rate",
    "driver.behaviour": "driving behaviour", "environment.ers": "road risk", "environment.weather": "weather",
    "environment.road": "road surface", "environment.traffic": "traffic", "environment.visibility": "visibility",
    "decision": "current advice", "overview": "overview",
}

# Checked in this order: specific parts before general ones. Whole words only.
TOPICS: list[tuple[str, tuple[str, ...]]] = [
    ("vehicle.engine", ("engine", "motor", "powertrain")),
    ("vehicle.battery", ("battery", "batteries", "charge", "charging")),
    ("vehicle.brakes", ("brake", "brakes", "braking")),
    ("vehicle.tires", ("tyre", "tyres", "tire", "tires", "wheel", "wheels")),
    ("driver.heart", ("heart", "pulse", "heart rate")),
    ("driver.behaviour", ("my driving", "driving style", "harsh", "how i drive", "how am i driving")),
    ("driver.wellness", ("tired", "sleepy", "fatigue", "fatigued", "wellness", "mood", "stressed", "stress",
                         "how am i", "how am i doing", "about me", "my state", "driver")),
    ("environment.weather", ("weather", "rain", "raining", "storm", "fog", "foggy", "snow", "sunny")),
    ("environment.road", ("road", "roads", "wet", "icy", "slippery", "grip", "surface")),
    ("environment.traffic", ("traffic", "congestion")),
    ("environment.visibility", ("visibility", "see the road", "can i see")),
    ("environment.ers", ("risk", "conditions", "environment", "outside", "dangerous")),
    ("vehicle.overall", ("car", "vehicle", "health score", "vhs", "the car doing")),
    ("decision", ("advice", "recommend", "recommendation", "what should i do", "why", "rule", "rules")),
    ("overview", ("overview", "home screen", "main screen", "summary", "everything")),
]


def detect_topic(text: str) -> str | None:
    low = " " + text.lower().replace("’", "'") + " "
    for target, words in TOPICS:
        if any(re.search(r"(?<![a-z])" + re.escape(w) + r"(?![a-z])", low) for w in words):
            return target
    return None


def _impaired(facts: dict) -> bool:
    return (facts.get("driver_reported_mood") in ("Tired", "Angry", "Stressed")
            or facts.get("driver_model_class") in ("fatigued", "stressed_agitated", "high_risk"))


def is_problem(target: str, facts: dict | None) -> bool:
    """Does the assessment flag this part? Only Table II thresholds on the facts; nothing is guessed."""
    if not facts:
        return False
    health = facts.get("component_health") or {}
    if target.startswith("vehicle.") and target != "vehicle.overall":
        return health.get(target.split(".")[1], 100) < COMPONENT_SERVICE
    if target == "vehicle.overall":
        return facts.get("vhs", 100) < VHS_SERVICE or any(v < COMPONENT_SERVICE for v in health.values())
    if target in ("driver.wellness", "driver.behaviour"):
        return _impaired(facts)
    if target.startswith("environment."):
        return facts.get("ers", 0) >= ERS_SLOW_DOWN
    if target == "decision":
        return facts.get("priority", 5) < 5
    return False


def focus_for(target: str | None, facts: dict | None) -> dict | None:
    if not target:
        return None
    return {"screen": SCREEN[target.split(".")[0]], "target": target, "label": LABEL[target],
            "problem": is_problem(target, facts)}


def briefing_focus(facts: dict | None) -> dict | None:
    """The part behind the decided recommendation; None when the rules found nothing (Safe Driving)."""
    if not facts or facts.get("priority", 5) >= 5:
        return None
    rec, health, ers = facts["recommendation"], facts.get("component_health") or {}, facts.get("ers", 0)
    target = None
    if rec == "Emergency Alert":
        if ers >= ERS_EMERGENCY:
            target = "environment.ers"
        elif health.get("brakes", 100) < BRAKE_CRITICAL:
            target = "vehicle.brakes"
        elif health.get("engine", 100) < ENGINE_CRITICAL:
            target = "vehicle.engine"
    elif rec == "Take Rest":
        target = "driver.wellness"
    elif rec == "Slow Down":
        target = "environment.ers" if ers >= ERS_SLOW_DOWN else "driver.wellness"
    elif rec == "Vehicle Service":
        low = sorted((v, k) for k, v in health.items() if v < COMPONENT_SERVICE)
        target = f"vehicle.{low[0][1]}" if low else "vehicle.overall"
    return focus_for(target or "decision", facts)


def topic_hint(focus: dict | None, facts: dict | None) -> str:
    """One line added to the LLM prompt so the reply is about what the screen now shows."""
    if not focus:
        return ""
    extra = ""
    if focus["target"] == "driver.heart":
        extra = " No heart-rate sensor is connected, so the heart rate is not measured; say so."
    elif focus["target"] == "driver.behaviour":
        extra = " Driving behaviour comes from a recorded trip; you have no numbers for it, so do not give any."
    state = "is flagged by the safety rules" if focus["problem"] else "is not flagged by the safety rules"
    return (f"\nThe screen now shows the {focus['label']}, which {state}. Answer the driver's question about it "
            f"using only the facts.{extra}")


def topic_reply(focus: dict, facts: dict | None) -> str:
    """Fixed factual answer about the part on screen (no LLM)."""
    if not facts:
        return "I haven't checked anything yet. Press START and I'll assess the situation first."
    t, rec = focus["target"], facts["recommendation"]
    tail = f' My advice right now is "{rec}".'
    health = facts.get("component_health") or {}
    if t.startswith("vehicle.") and t != "vehicle.overall":
        v = health.get(t.split(".")[1])
        state = ("that's below the service level of 40, so it needs attention" if focus["problem"]
                 else "the safety rules see that as fine")
        part = {"brakes": "brake", "tyres": "tyre"}.get(focus["label"], focus["label"])   # "brake health", not "brakes"
        return f"Your {part} health is {v} out of 100; {state}." + tail
    if t == "vehicle.overall":
        return f"The vehicle health score is {facts.get('vhs')} out of 100." + tail
    if t == "driver.heart":
        return "There's no heart-rate sensor connected, so I don't know your heart rate." + tail
    if t.startswith("driver."):
        mood = (facts.get("driver_reported_mood") or "not reported").lower()
        cls = (facts.get("driver_model_class") or "not available").replace("_", " ")
        return (f"You told me you're feeling {mood}, and the wellness model's estimate is {cls}. "
                "That's only an estimate, not a diagnosis." + tail)
    if t.startswith("environment."):
        e = facts.get("environment_inputs") or {}
        return (f"The road risk score is {facts.get('ers')} out of 100: {str(e.get('weather', '')).lower()} weather, "
                f"{str(e.get('road', '')).lower()} road, traffic density {e.get('traffic_density')} and visibility "
                f"{e.get('visibility_km')} kilometres." + tail)
    reasons = "; ".join(facts.get("because") or []) or "nothing in the rules raised a concern"
    return f'My advice right now is "{rec}". The reason: {reasons}.'
