"""Plain-language explanation of a CARA decision: Llama 3 (via Ollama, through LangChain) with strict output checks.

What the LLM may and may not do
- It receives ONLY the snapshot's `explanation_facts` (decided recommendation + the facts behind it).
- It only re-words. The recommendation is decided earlier by the deterministic Table II rules and never changes here.
- Its text is shown only if it passes every check below; otherwise CARA shows a fixed template sentence instead:
    1. states the decided recommendation word for word;
    2. names no OTHER recommendation (so it cannot suggest different advice);
    3. every number it writes appears in the facts (no invented readings or thresholds);
    4. no medical / diagnostic / facial-recognition wording (CARA is not a diagnosis tool and reads no faces);
    5. reasonable length.
The response always says which one was used (`source`: "llm" or "template") and why.

Configuration (environment variables, all optional):
  CARA_OLLAMA_URL   default http://127.0.0.1:11434
  CARA_LLM_MODEL    default llama3:8b  (pull once with:  ollama pull llama3:8b)
  CARA_LLM_TIMEOUT  seconds, default 120 (CPU generation is slow)
  CARA_LLM_ENABLED  set to 0 to always use the template
"""

from __future__ import annotations

import json
import logging
import os
import re
from typing import Callable

import httpx

log = logging.getLogger("cara.explainer")

RECOMMENDATIONS = ("Emergency Alert", "Take Rest", "Slow Down", "Vehicle Service", "Safe Driving")
BANNED = ("diagnos", "disorder", "depress", "anxiety", "medication", "medicine", "doctor", "therapy", "therapist",
          "clinical", "prescri", "mental", "symptom", "facial", "camera", "your face",
          # interpreting a self-reported mood psychologically (found in evaluation run 2)
          "distress", "reckless", "emotional state", "psycholog",
          # found by reading the held-out run ("Angry, which may impair their judgment")
          "impair", "judgment", "judgement", "reaction time")
MAX_CHARS = 900
NUMBER = re.compile(r"(?<![\w.])\d+(?:\.\d+)?")

SYSTEM_PROMPT = """You explain a driving-safety recommendation made by CARA, an advisory research prototype.
Rules you must follow:
- The recommendation is already decided. Repeat it exactly as given, in quotes, and do not change or soften it.
- Do not suggest any other recommendation and do not add new safety conditions.
- Use only the facts provided. Do not invent numbers; if you mention a number, copy it exactly from the facts.
- Do not give medical or psychological advice or any diagnosis. Driver mood is self-reported by the driver:
  say only "the driver reported feeling <mood>". Do not interpret the mood or say what it indicates, and do not
  claim risks or consequences that are not in the facts.
- Write 2 to 4 short, friendly sentences in plain English for the driver. No lists, no headings, no preamble.
Meaning of the terms in the facts (use these meanings only):
- VHS = Vehicle Health Score, 0-100, higher is healthier (weighted from battery, brakes, engine and tires).
- ERS = Environmental Risk Score, 0-100, higher means riskier weather, road, traffic and visibility.
- component_health = health of each part, 0-100, higher is healthier.
- driver_reported_mood = how the driver said they feel; driver_model_class = output of a wellness model.
- because = the rule conditions that produced the recommendation.
- priority = 1 (most urgent) to 5 (least urgent)."""

TERMS = {"vhs": "vehicle health score", "ers": "environmental risk score"}
EXPANSION = re.compile(r"([A-Za-z][A-Za-z \-]{2,40}?)\s*\((VHS|ERS)\)")
PREAMBLE = re.compile(r"^\s*(here(?:'|’)?s|here is|sure|okay|ok)\b[^\n]*:\s*\n+", re.IGNORECASE)

Generate = Callable[[str, str], str]          # (system_prompt, user_prompt) -> text


def facts_for_prompt(facts: dict) -> dict:
    return {k: v for k, v in facts.items() if k != "instructions_for_llm"}


def user_prompt(facts: dict) -> str:
    return ("Decision facts (JSON):\n" + json.dumps(facts_for_prompt(facts), indent=1)
            + f'\n\nExplain why CARA recommends "{facts["recommendation"]}". '
            f'Begin your answer exactly with: CARA recommends "{facts["recommendation"]}"')


def clean_text(text: str) -> str:
    """Remove a chatty preamble line ("Here's a friendly explanation:") and wrapping quotes; nothing else."""
    text = PREAMBLE.sub("", text.strip(), count=1).strip()
    if len(text) > 1 and text[0] == text[-1] == '"' and text.count('"') == 2:
        text = text[1:-1].strip()
    return text


def _numbers_in(obj) -> list[float]:
    if isinstance(obj, bool) or obj is None:
        return []
    if isinstance(obj, (int, float)):
        return [float(obj)]
    if isinstance(obj, str):
        return [float(x) for x in NUMBER.findall(obj)]
    if isinstance(obj, dict):
        return [n for v in obj.values() for n in _numbers_in(v)]
    if isinstance(obj, (list, tuple)):
        return [n for v in obj for n in _numbers_in(v)]
    return []


def _number_supported(x: float, allowed: list[float]) -> bool:
    for f in allowed:
        if abs(x - f) <= 0.05:
            return True
        if x.is_integer() and (x == round(f) or x == int(f)):      # "54" for 54.3 is acceptable rounding
            return True
    return False


def check_text(text: str, facts: dict) -> dict:
    """Run every guard; returns {"passed": bool, "failures": [...]}."""
    failures, low = [], text.lower()
    rec = facts["recommendation"]
    if rec.lower() not in low:
        failures.append(f'does not state the recommendation "{rec}"')
    others = [r for r in RECOMMENDATIONS if r != rec and r.lower() in low]
    if others:
        failures.append(f"mentions other recommendation(s): {', '.join(others)}")
    allowed = _numbers_in(facts_for_prompt(facts)) + [1.0, 2.0, 3.0, 4.0, 5.0, 100.0]   # priority scale, "/100"
    invented = [n for n in NUMBER.findall(text) if not _number_supported(float(n), allowed)]
    if invented:
        failures.append(f"numbers not in the facts: {', '.join(invented[:5])}")
    wrong = [f"{m.group(1).strip()} ({m.group(2)})" for m in EXPANSION.finditer(text)
             if not m.group(1).strip().lower().endswith(TERMS[m.group(2).lower()])]
    if wrong:
        failures.append(f"wrong meaning of a term: {', '.join(wrong)}")
    banned = [b for b in BANNED if re.search(r"\b" + re.escape(b), low)]     # word start: not "environ-mental"
    if banned:
        failures.append(f"forbidden wording: {', '.join(banned)}")
    if not text.strip():
        failures.append("empty")
    if len(text) > MAX_CHARS:
        failures.append(f"too long ({len(text)} chars)")
    return {"passed": not failures, "failures": failures}


def template_text(facts: dict) -> str:
    """Deterministic wording built only from the facts (always available)."""
    reasons = "; ".join(facts["because"]) if facts.get("because") else "no rule raised a concern"
    return (f'CARA recommends "{facts["recommendation"]}" (priority {facts["priority"]} of 5, 1 = most urgent). '
            f"Why: {reasons}. Vehicle Health Score {facts['vhs']}/100; environmental risk {facts['ers']}/100. "
            "Driver mood is as reported by the driver. CARA is advisory only.")


def ollama_generate(url: str, model: str, timeout: float, temperature: float = 0.0, num_predict: int = 220) -> Generate:
    """LangChain ChatOllama call (imported lazily so the API runs without it). Explanations use temperature 0;
    the conversation layer uses a little more for natural chat."""
    from langchain_core.messages import HumanMessage, SystemMessage
    from langchain_ollama import ChatOllama

    llm = ChatOllama(model=model, base_url=url, temperature=temperature, seed=7, num_predict=num_predict,
                     client_kwargs={"timeout": timeout})

    def generate(system: str, user: str) -> str:
        return str(llm.invoke([SystemMessage(content=system), HumanMessage(content=user)]).content).strip()
    return generate


class Explainer:
    def __init__(self, generate: Generate | None, model: str | None, url: str | None = None):
        self._generate, self.model, self.url = generate, model, url

    @classmethod
    def from_env(cls) -> "Explainer":
        if os.environ.get("CARA_LLM_ENABLED", "1") == "0":
            return cls(None, None)
        url = os.environ.get("CARA_OLLAMA_URL", "http://127.0.0.1:11434").rstrip("/")
        model = os.environ.get("CARA_LLM_MODEL", "llama3:8b")
        try:
            gen = ollama_generate(url, model, float(os.environ.get("CARA_LLM_TIMEOUT", "120")))
        except ImportError:
            log.warning("langchain-ollama not installed: explanations use the template")
            return cls(None, model, url)
        return cls(gen, model, url)

    def status(self) -> dict:
        """Cheap reachability check for /health (does not generate anything)."""
        if self._generate is None or not self.url:
            return {"enabled": False, "model": self.model}
        try:
            names = [m["name"] for m in httpx.get(f"{self.url}/api/tags", timeout=1.5).json().get("models", [])]
        except (httpx.HTTPError, ValueError):
            return {"enabled": True, "model": self.model, "reachable": False, "model_pulled": False}
        return {"enabled": True, "model": self.model, "reachable": True, "model_pulled": self.model in names}

    def explain(self, facts: dict) -> dict:
        fallback = {"text": template_text(facts), "source": "template", "model": None,
                    "label": "Fixed template wording of the deterministic decision (no LLM)."}
        if self._generate is None:
            return {**fallback, "fallback_reason": "LLM disabled or not installed"}
        try:
            text = clean_text(self._generate(SYSTEM_PROMPT, user_prompt(facts)))
        except Exception as e:                       # Ollama not running, model not pulled, timeout ...
            log.warning("LLM unavailable: %s: %s", type(e).__name__, str(e)[:200])
            return {**fallback, "fallback_reason": f"LLM unavailable ({type(e).__name__})"}
        checks = check_text(text, facts)
        if not checks["passed"]:
            log.warning("LLM text rejected: %s", checks["failures"])
            return {**fallback, "fallback_reason": "LLM text failed checks", "rejected_llm_text": text,
                    "checks": checks}
        return {"text": text, "source": "llm", "model": self.model, "checks": checks,
                "label": f"Wording generated by {self.model} from the decision facts only. The recommendation "
                         "comes from the deterministic rules; the text was checked to keep it unchanged."}
