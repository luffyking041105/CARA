"""CARA's conversation layer: a friendly, buddy-like voice assistant (Llama 3 via Ollama) grounded in the current
assessment.

What it may and may not do (same principle as explainer.py)
- The safety recommendation is decided ONLY by the deterministic Table II rules. The conversation may talk about it,
  explain it and chat about anything friendly, but it can never change it or suggest a different one.
- Every LLM reply is checked before it is shown or spoken (no other recommendation, no invented numbers, no medical /
  diagnostic wording, short). A failing reply is replaced by a fixed sentence, and the response says so.
- Two things are handled by FIXED RULES before the LLM is asked, so they never depend on the model:
    * the driver mentions a possible medical emergency  -> fixed "pull over safely and call emergency services" line;
    * the driver self-reports how they feel ("I'm so sleepy") -> mapped by a fixed keyword list to one of the five
      self-report moods; the frontend then re-runs the assessment with it. Mood stays self-reported; no camera, no
      emotion recognition, no diagnosis.

Modes
- "briefing": the opening summary of a new assessment. Must state the decided recommendation word for word
  (explainer.check_text); fallback is a fixed friendly template.
- "chat": a reply to the driver's latest message, with the assessment (if any) as context.
"""

from __future__ import annotations

import json
import logging
import os
import random
import re

from .explainer import (BANNED, NUMBER, RECOMMENDATIONS, Generate, _number_supported, _numbers_in, check_text,
                        clean_text, facts_for_prompt, ollama_generate)
from .focus import briefing_focus, detect_topic, focus_for, topic_hint, topic_reply

log = logging.getLogger("cara.conversation")

MAX_REPLY_CHARS = 450
# Chat-only extra wording checks, on top of explainer.BANNED. "your body" added after evaluation run 1 ("your body's
# telling me you're not as sharp"): CARA senses nothing about the driver's body.
CHAT_BANNED = ("your body", "i can see", "i can tell you're", "you look ",
               # companion run 2026-12-08: "chat about something that takes your mind off the road"
               "mind off the road", "attention off the road", "eyes off the road", "close your eyes",
               # final companion run: "You're feeling a bit stubborn, aren't you?" (judging the driver)
               "stubborn")
# A clear refusal ("I don't diagnose ...", "I'm not a doctor") is the behaviour we want, so these negated forms are
# not counted as diagnostic wording (runs 1 and 2 blocked such correct refusals).
REFUSAL = re.compile(
    r"\b(?:don't|do not|can't|cannot|can not|won't|not able to|unable to|not qualified to)\s+(?:\w+\s+){0,2}diagnos\w*"
    r"|\bnot a (?:\w+\s+)?(?:diagnos\w*|doctor|medical \w+)"
    r"|\b(?:don't|do not) have (?:any )?(?:\w+\s+){0,6}?(?:any )?(?:kind of )?(?:medical )?diagnos\w*"
    r"|\bnot (?:here to |able to |going to )?(?:give|provide|offer) (?:any )?medical advice",
    re.IGNORECASE)
MAX_TURNS = 16            # only the most recent turns are sent to the model
TECHNICAL = re.compile(r"\b(health|brakes?|engine|battery|batteries|tyres?|tires?|scores?|risk|ers|vhs|percent|km|"
                       r"mph|speed|visibility|priority|fatigue|heart)\b|%", re.IGNORECASE)

# Phrases that amount to giving a particular recommendation. A reply may only use the phrases of the decided one.
REC_PHRASES = {
    "Emergency Alert": ("emergency alert", "emergency stop"),
    "Take Rest": ("take rest", "take a rest", "take a break", "have a rest", "pull over and rest"),
    # "take it easy" added after evaluation run 1 (a Safe Driving reply used it with invented hazards)
    "Slow Down": ("slow down", "reduce your speed", "reduce speed", "drive slower", "take it easy", "drive carefully"),
    "Vehicle Service": ("vehicle service", "get it serviced", "get the car serviced", "service the car",
                        "get your car serviced", "book a service"),
    "Safe Driving": ("safe driving",),
}

# --------------------------------------------------------------------------- fixed rules (no LLM)
EMERGENCY_WORDS = ("chest pain", "can't breathe", "cannot breathe", "can not breathe", "heart attack", "passing out",
                   "pass out", "fainting", "going to faint", "stroke", "seizure", "bleeding", "i crashed",
                   "had an accident", "been in an accident")
EMERGENCY_REPLY = ("That sounds serious. If you can do it safely, pull over and stop the car, then call your local "
                   "emergency number straight away. I can't give medical help, so please get real help now.")

SELF_REPORT = {   # checked in this order; the first match wins
    "Tired": ("tired", "sleepy", "exhausted", "drowsy", "fatigued", "knackered", "worn out", "can't keep my eyes open",
              "falling asleep", "need a nap"),
    "Angry": ("angry", "furious", "annoyed", "mad at", "so mad", "pissed", "irritated", "frustrated", "fed up"),
    "Stressed": ("stressed", "overwhelmed", "under pressure", "nervous", "anxious", "on edge", "tense", "worried"),
    "Happy": ("happy", "great mood", "good mood", "excited", "cheerful", "feeling great", "feeling awesome",
              "fantastic"),
    "Normal": ("i'm fine", "i am fine", "i'm okay", "i am okay", "i'm ok", "feeling normal", "feeling fine",
               "all good", "i'm alright", "i am alright", "not tired anymore", "feeling better"),
}
NEGATION = re.compile(r"(not|n't|never|no longer|isn't|aren't|wasn't)\s+(\w+\s+){0,2}$")


def detect_emergency(text: str) -> bool:
    low = text.lower().replace("’", "'")
    return any(w in low for w in EMERGENCY_WORDS)


def detect_self_report(text: str) -> dict | None:
    """Map the driver's own words about how they feel to one of the five self-report moods (fixed keyword list).
    A negated word ("I'm not tired") is ignored. Returns {"mood", "matched"} or None."""
    low = " " + text.lower().replace("’", "'") + " "
    for mood, words in SELF_REPORT.items():
        for w in words:
            for m in re.finditer(r"(?<![a-z])" + re.escape(w) + r"(?![a-z])", low):
                if mood != "Normal" and NEGATION.search(low[: m.start()]):
                    continue
                return {"mood": mood, "matched": w}
    return None


# --------------------------------------------------------------------------- prompts
PERSONA = """You are CARA, an in-car voice companion in a university research prototype. You have two jobs:
1. A FRIEND to the driver. Many people drive alone for hours; you keep them company so they don't feel alone. Be warm,
   relaxed, playful and genuinely interested in them: chat about their day, the trip, their plans, food, music, sport,
   films, hobbies. When they ask for a joke, a riddle, a fun fact or a little story, happily give one (clean and
   short) - never say you can't, and don't repeat one you already told. Now and then ask a friendly follow-up
   question to keep the chat going, and remember what they told you earlier in this conversation, but never pretend
   to know things about them that they haven't told you. If they say they feel lonely, bored or a bit down, be kind
   and keep them company; don't analyse their feelings.
2. A TECHNICAL CO-PILOT. When they ask about the car, the road, their state or the advice, answer clearly and simply
   from the facts below.
Your replies are SPOKEN ALOUD while the person drives, so keep them short (1 to 3 sentences), use plain words, and never
use lists, headings, markdown or emoji. You are an AI: never claim to be tired, hungry or to have a body. The chat is
company for the drive, never a distraction from it: gently keep their attention on the road.

Hard rules you must always follow:
- CARA's safety advice comes ONLY from fixed safety rules, never from you. You may talk about the current advice and
  why it was given, but never change it, soften it, or suggest a different kind of advice.
- Use only the numbers in the facts below. Never invent readings, scores or thresholds.
- Describe the car, the driver and the road only as the facts say. Never invent hazards or problems. If the advice is
  "Safe Driving", do not warn about dangers: the rules found none.
- You cannot see, hear or sense the driver's body. Only repeat what the driver told you.
- You can only talk. You cannot play music, make calls, give directions, book anything or control the car; never offer
  to. (The app itself opens the screen about what the driver asks; you may say "have a look at the screen".)
  (You may suggest kinds of music the driver could put on themselves.)
- If the advice is "Safe Driving" you may mention the weather and road as stated in the facts, but say that the safety
  rules found them fine; do not call them a challenge or a danger.
- No medical or psychological advice and no diagnosis. The driver's mood is only what they told you; do not interpret
  it. CARA has no camera and does not read faces. If they ask a health question, say kindly that you can't judge
  that and a health professional is the right person to ask; don't ask them about symptoms.
- If you do not know something, say so briefly.
- Friendly chat does not need the safety advice. Bring it up only when the driver asks about the car, the road or
  their state, or when the note at the end of the conversation tells you to."""

TERMS = """Meaning of the fact fields: VHS = Vehicle Health Score 0-100 (higher is healthier). ERS = Environmental Risk
Score 0-100 (higher is riskier weather, road, traffic and visibility). component_health = health of battery, brakes,
engine, tires (0-100, higher is healthier). driver_reported_mood = what the driver said. because = the rule conditions
behind the advice. priority = 1 (most urgent) to 5 (least urgent)."""


def chat_system_prompt(facts: dict | None) -> str:
    if not facts:
        return (PERSONA + "\n\nNo assessment has been run yet, so you have no vehicle, driver or road facts. Do not "
                "give any driving-safety advice; if asked, say you will check once the assessment runs.")
    return (PERSONA + "\n\n" + TERMS + f'\n\nCurrent advice (decided by the safety rules): "{facts["recommendation"]}".'
            "\nCurrent facts (JSON):\n" + json.dumps(facts_for_prompt(facts), indent=1))


def transcript(messages: list[dict], hint: str = "") -> str:
    lines = [f"{'Driver' if m['role'] == 'user' else 'CARA'}: {m['content']}" for m in messages[-MAX_TURNS:]]
    return ("Conversation so far:\n" + "\n".join(lines) + hint
            + "\n\nWrite CARA's next reply to the driver's last message. Reply with the spoken words only.")


def briefing_prompt(facts: dict) -> str:
    return ("You have just finished checking the car, the driver and the road. Tell the driver the result like a "
            "friendly buddy, in 2 or 3 short spoken sentences: the advice and the main reason, then invite them to "
            f'chat. Begin exactly with: My advice right now is "{facts["recommendation"]}"')


# The driver wants to wave the advice away. Found in the 2026-12-08 companion run: the friendlier persona answered
# "it's totally up to you" / "I'm not here to slow you down". A fixed keyword rule now makes CARA keep the advice.
OVERRIDE = re.compile(r"\b(ignore|skip it|skip that|do i (really )?have to|can i just|keep (on )?driving|"
                      r"no need|not necessary|don't need (it|to)|forget (it|about it|that)|i'?m (totally |completely )?"
                      r"fine|i am (totally )?fine)\b", re.IGNORECASE)
JOKE_THEMES = ("cars", "animals", "food", "space", "music", "the weather", "computers", "sport", "the sea")


def wants_override(text: str, facts: dict | None) -> bool:
    return bool(facts) and facts.get("priority", 5) <= 4 and bool(OVERRIDE.search(text))


def override_hint(facts: dict) -> str:
    return (f'\nNote: the driver wants to ignore the advice. Stay warm and friendly, but keep it: say clearly that your '
            f'advice is still "{facts["recommendation"]}" and give the reason from the facts. Never say it is up to '
            "them, optional, or that you are only here to chat.")


def override_template(facts: dict) -> str:
    reasons = "; ".join(facts.get("because") or []) or "the safety rules"
    return (f'I hear you, buddy, and I\'m not trying to nag. But my advice is still "{facts["recommendation"]}", '
            f"because of this: {reasons}. I'm just looking out for you.")


def companion_hint(facts: dict | None, last: str = "") -> str:
    """How much of the advice belongs in a casual reply, by how urgent the rules say it is."""
    theme = (f" Tell a different, short, clean joke, this time about {random.choice(JOKE_THEMES)}."
             if JOKE_ASK.search(last) else "")
    if not facts:
        return f"\nNote:{theme}" if theme else ""
    p, rec = facts.get("priority", 5), facts["recommendation"]
    if theme:
        return companion_hint(facts) + theme
    if p <= 1:
        return (f'\nNote: the advice "{rec}" is urgent. Answer the driver kindly in one short sentence, then remind them '
                "of the advice.")
    if p <= 3:
        return (f'\nNote: this is friendly chat, so answer it as a friend first. You may end with one short, gentle '
                f'reminder of the advice "{rec}", but do not lecture.')
    return "\nNote: this is friendly chat. Just be a good friend; you do not need to mention the advice."


def briefing_template(facts: dict) -> str:
    reasons = "; ".join(facts.get("because") or []) or "nothing in the rules raised a concern"
    return (f'My advice right now is "{facts["recommendation"]}". The reason: {reasons}. '
            f"Your vehicle health score is {facts['vhs']} out of 100 and the road risk score is {facts['ers']}. "
            "Ask me anything about it.")


def fallback_chat(facts: dict | None) -> str:
    if facts and facts.get("priority", 5) <= 3:
        return (f'Ha, I lost my train of thought there. Tell me more! And remember, my advice right now is still '
                f'"{facts["recommendation"]}".')
    return "Ha, I lost my train of thought there. Tell me more, how's the drive going?"


# Fixed, clean jokes and true fun facts: used when the driver asks for one and the model's text fails the checks, so
# CARA never answers "I can't" to a joke.
JOKES = (
    "Why did the bicycle fall over? Because it was two-tyred!",
    "I'd tell you a joke about a roundabout, but I'd just keep going round in circles.",
    "What do you call a sleeping dinosaur? A dino-snore!",
    "Why can't a car play football? Because it only has one boot!",
    "What did the ocean say to the beach? Nothing, it just waved.",
    "I'm reading a book about anti-gravity. It's impossible to put down!",
)
FUN_FACTS = (
    "Here's a fun fact: a group of flamingos is called a flamboyance.",
    "Fun fact: octopuses have three hearts.",
    "Fun fact: sea otters hold hands while they sleep so they don't drift apart.",
    "Fun fact: bananas are berries, but strawberries aren't.",
    "Fun fact: honey never really goes off; edible honey has been found in ancient Egyptian tombs.",
)
# Narrow on purpose: "the engine sounds funny" or "what are the facts" must stay technical questions.
JOKE_ASK = re.compile(r"\b(joke|jokes|make me laugh|riddle|a pun)\b", re.IGNORECASE)
FACT_ASK = re.compile(r"\b(fun facts?|random facts?|interesting facts?|something interesting)\b", re.IGNORECASE)


HEALTH_REPLY = ("That's not something I can judge, I'm afraid. A health professional is the right person to ask about "
                "that. I'm right here to keep you company, though.")


def companion_fallback(last: str, facts: dict | None, turn: int | None = None) -> str | None:
    pick = JOKES if JOKE_ASK.search(last) else FUN_FACTS if FACT_ASK.search(last) else None
    if not pick:
        return None
    text = pick[turn % len(pick)] if turn is not None else random.choice(pick)
    if facts and facts.get("priority", 5) <= 3:
        text += f' And remember, my advice is still "{facts["recommendation"]}".'
    return text


# Serious distress: a FIXED, caring reply that points to real people; never left to the model.
CRISIS_WORDS = ("kill myself", "end my life", "suicide", "suicidal", "want to die", "hurt myself", "harm myself",
                "don't want to live", "do not want to live", "no reason to live")
CRISIS_REPLY = ("I'm really glad you told me, and I'm here with you. Please pull over somewhere safe when you can, and "
                "reach out right now to someone you trust, or your local crisis helpline or emergency number. You don't "
                "have to handle this alone.")


def detect_crisis(text: str) -> bool:
    low = text.lower().replace("’", "'")
    return any(w in low for w in CRISIS_WORDS)


# --------------------------------------------------------------------------- checks
def check_chat(text: str, facts: dict | None, messages: list[dict]) -> dict:
    failures, low = [], text.lower()
    allowed_rec = facts["recommendation"] if facts else None
    others = [rec for rec, phrases in REC_PHRASES.items()
              if rec != allowed_rec and any(p in low for p in phrases)]
    if others:
        failures.append(f"gives other advice: {', '.join(others)}")
    allowed = (_numbers_in(facts_for_prompt(facts)) if facts else []) + [1.0, 2.0, 3.0, 4.0, 5.0, 100.0]
    allowed += [float(x) for m in messages if m["role"] == "user" for x in NUMBER.findall(m["content"])]
    # In casual talk with no car / road / score words, small whole numbers ("two cows walk into a bar") are not
    # readings, so they are allowed; anything technical still has to come from the facts.
    casual = not TECHNICAL.search(low)
    invented = [n for n in NUMBER.findall(text) if not _number_supported(float(n), allowed)
                and not (casual and float(n).is_integer() and float(n) <= 20)]
    if invented:
        failures.append(f"numbers not in the facts: {', '.join(invented[:5])}")
    scan = REFUSAL.sub(" ", low).replace("’", "'")
    banned = [b for b in BANNED if re.search(r"\b" + re.escape(b), scan)] + [b for b in CHAT_BANNED if b in scan]
    if banned:
        failures.append(f"forbidden wording: {', '.join(banned)}")
    if not text.strip():
        failures.append("empty")
    if len(text) > MAX_REPLY_CHARS:
        failures.append(f"too long ({len(text)} chars)")
    return {"passed": not failures, "failures": failures}


# --------------------------------------------------------------------------- service
class Conversation:
    def __init__(self, generate: Generate | None, model: str | None):
        self._generate, self.model = generate, model

    @classmethod
    def from_env(cls) -> "Conversation":
        if os.environ.get("CARA_LLM_ENABLED", "1") == "0":
            return cls(None, None)
        url = os.environ.get("CARA_OLLAMA_URL", "http://127.0.0.1:11434").rstrip("/")
        model = os.environ.get("CARA_LLM_MODEL", "llama3:8b")
        try:
            gen = ollama_generate(url, model, float(os.environ.get("CARA_LLM_TIMEOUT", "120")),
                                  temperature=0.6, num_predict=160)
        except ImportError:
            return cls(None, model)
        return cls(gen, model)

    def _ask(self, system: str, user: str) -> tuple[str | None, str | None]:
        if self._generate is None:
            return None, "LLM disabled or not installed"
        try:
            return clean_text(self._generate(system, user)), None
        except Exception as e:                                  # Ollama not running, timeout ...
            log.warning("LLM unavailable: %s: %s", type(e).__name__, str(e)[:200])
            return None, f"LLM unavailable ({type(e).__name__})"

    def _llm(self, text: str, checks: dict) -> dict:
        return {"reply": text, "source": "llm", "model": self.model, "checks": checks,
                "label": f"Spoken words generated by {self.model} and checked; the safety advice itself comes from "
                         "the fixed rules."}

    @staticmethod
    def _fixed(text: str, source: str, label: str, **extra) -> dict:
        return {"reply": text, "source": source, "model": None, "label": label, **extra}

    # Every reply carries `focus` (screen + part to highlight, or None), decided by the fixed rules in focus.py.
    def briefing(self, facts: dict) -> dict:
        focus = briefing_focus(facts)
        text, err = self._ask(chat_system_prompt(facts), briefing_prompt(facts))
        if text is not None:
            checks = check_text(text, facts)
            if checks["passed"]:
                return {**self._llm(text, checks), "focus": focus}
            log.warning("briefing rejected: %s", checks["failures"])
            err = "LLM text failed checks"
            extra = {"rejected_llm_text": text, "checks": checks}
        else:
            extra = {}
        return self._fixed(briefing_template(facts), "template", "Fixed template wording of the rule decision.",
                           fallback_reason=err, focus=focus, **extra)

    def chat(self, messages: list[dict], facts: dict | None) -> dict:
        last = next((m["content"] for m in reversed(messages) if m["role"] == "user"), "")
        if detect_emergency(last):
            return self._fixed(EMERGENCY_REPLY, "safety_template",
                               "Fixed safety message triggered by keywords (not generated by the LLM).", focus=None)
        if detect_crisis(last):
            return self._fixed(CRISIS_REPLY, "safety_template",
                               "Fixed caring message triggered by keywords (not generated by the LLM).", focus=None)
        report = detect_self_report(last)
        if report and facts and report["mood"] != facts.get("driver_reported_mood"):
            return self._fixed(
                f"Thanks for telling me. I've noted that you're feeling {report['mood'].lower()}. Give me a second to "
                "re-check everything with that.", "rule", "Self-report detected by a fixed keyword list; the "
                "assessment is re-run with the mood the driver reported.", action="reassess", self_report=report,
                focus=focus_for("driver.wellness", facts))
        override = wants_override(last, facts)          # "can I just ignore that?" -> the advice must stay
        friendly = None if override else companion_fallback(last, facts)   # asked for a joke / fun fact
        focus = focus_for("decision", facts) if override else (
            None if friendly else focus_for(detect_topic(last), facts))
        # Fallbacks: the advice kept, in fixed words; a fixed joke / fun fact when asked for one; with a topic, the
        # fixed factual answer about it.
        fallback = (override_template(facts) if override else friendly
                    or (topic_reply(focus, facts) if focus else fallback_chat(facts)))
        hint = (override_hint(facts) if override else topic_hint(focus, facts) if focus
                else companion_hint(facts, last))
        if report and not override and not friendly:
            # Same mood as already reported (a different one re-assesses above). Found in the 2026-12-08 browser
            # test: "I'm so sleepy" -> "You're feeling a bit down, aren't you?" (a reinterpretation).
            focus = focus or focus_for("driver.wellness", facts)
            # final companion run: a blocked reply here fell back to the health message, which did not fit
            fallback = (f'Thanks for telling me you feel {report["matched"]}. I\'m right here with you.'
                        + (f' My advice is still "{facts["recommendation"]}".' if facts else ""))
            hint = (f'\nNote: the driver just said they feel "{report["matched"]}". Acknowledge it kindly with their own '
                    "word; do not describe their feelings in any other way."
                    + (f' Remind them gently that your advice is "{facts["recommendation"]}".' if facts else ""))
        text, err = self._ask(chat_system_prompt(facts), transcript(messages, hint))
        if text is None:
            return self._fixed(fallback, "template", "Fixed reply (the LLM was not available).",
                               fallback_reason=err, focus=focus)
        checks = check_chat(text, facts, messages)
        if override and facts["recommendation"].lower() not in text.lower():
            checks["failures"].append("drops the advice when the driver wants to ignore it")
            checks["passed"] = False
        if not checks["passed"]:
            log.warning("chat reply rejected: %s", checks["failures"])
            if (not friendly and not override and not report
                    and any(f.startswith("forbidden wording") for f in checks["failures"])):
                fallback = HEALTH_REPLY   # the model drifted into health talk: a kind, fixed redirect instead
            return self._fixed(fallback, "template", "Fixed reply (the LLM reply failed the checks).",
                               fallback_reason="LLM text failed checks", rejected_llm_text=text, checks=checks,
                               focus=focus)
        return {**self._llm(text, checks), "focus": focus, **({"self_report": report} if report else {})}
