"""Evaluate the Llama 3 explanation layer on real generations (GENUINE results, needs Ollama + the model pulled).

For a fixed, seeded set of assessments covering all five recommendations it asks the explainer for an explanation
and records: did the LLM text pass every guard check, which check failed, and how long generation took.
Inputs are direct component values (labelled simulated) so that all five outcomes are covered; the decision is made
by the deterministic engine as always. Nothing is stored in Supabase.

Run from the repository root:
    python backend/evaluation/llm_explanation_eval.py                      # development set (seed 20261207)
    python backend/evaluation/llm_explanation_eval.py 777 heldout          # fresh cases never used for tuning
"""

from __future__ import annotations

import json
import platform
import random
import statistics
import sys
import time
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app import services  # noqa: E402
from app.explainer import Explainer  # noqa: E402
from cara_core import CaraAggregator  # noqa: E402
from cara_core.driver_twin import DriverObservation  # noqa: E402
from cara_core.environment_twin import EnvironmentObservation  # noqa: E402

OUT = ROOT / "evaluation" / "reports"
PER_RECOMMENDATION = 6
SEED = int(sys.argv[1]) if len(sys.argv) > 1 else 20261207    # 20261207 = development set used to tune the prompt
TAG = sys.argv[2] if len(sys.argv) > 2 else "dev"             # use a new seed + tag for a held-out check


def candidate(rng: random.Random) -> dict:
    """One random but plausible what-if situation (component values are simulated inputs)."""
    low = rng.random() < 0.4
    health = {c: round(rng.uniform(5, 60) if low and rng.random() < 0.5 else rng.uniform(55, 100), 1)
              for c in ("battery", "brakes", "engine", "tires")}
    return {"vehicle": {c: {"health": h, "source": "simulated (evaluation)"} for c, h in health.items()},
            "driver": {"reported_mood": rng.choice(["Normal", "Happy", "Tired", "Angry", "Stressed"])},
            "environment": {"weather": rng.choice(["Clear", "Rain", "Fog", "Storm"]),
                            "road": rng.choice(["Dry", "Wet", "Icy"]),
                            "traffic_density": round(rng.uniform(0, 1), 2),
                            "visibility_km": round(rng.uniform(0.2, 10), 1)}}


def build_cases() -> list[dict]:
    rng, agg, by_rec = random.Random(SEED), CaraAggregator("reported"), defaultdict(list)
    for _ in range(20000):
        body = candidate(rng)
        from app.schemas import AssessIn
        a = AssessIn(**body, driver_mode="reported")
        snap = agg.assess(services.vehicle_obs(a.vehicle), services.driver_obs(a.driver),
                          services.environment_obs(a.environment))
        rec = snap["decision"]["recommendation"]
        if len(by_rec[rec]) < PER_RECOMMENDATION:
            by_rec[rec].append(services.jsonable(snap["explanation_facts"]))
        if len(by_rec) == 5 and all(len(v) == PER_RECOMMENDATION for v in by_rec.values()):
            break
    return [f for rec in sorted(by_rec) for f in by_rec[rec]]


def main() -> None:
    explainer = Explainer.from_env()
    st = explainer.status()
    if not (st.get("reachable") and st.get("model_pulled")):
        sys.exit(f"Ollama not ready: {st}")
    version = httpx.get(f"{explainer.url}/api/version", timeout=3).json().get("version")
    cases = build_cases()
    for _ in range(3):                                           # warm-up (model load), not timed
        if explainer.explain(cases[0]).get("fallback_reason", "").startswith("LLM unavailable") is False:
            break
    rows = []
    for i, facts in enumerate(cases, 1):
        t0 = time.perf_counter()
        r = explainer.explain(facts)
        dt = time.perf_counter() - t0
        rows.append({"case": i, "recommendation": facts["recommendation"], "source": r["source"],
                     "passed": r["source"] == "llm", "seconds": round(dt, 2),
                     "failures": (r.get("checks") or {}).get("failures", []) if r["source"] != "llm" else [],
                     "fallback_reason": r.get("fallback_reason"),
                     "text": r["text"] if r["source"] == "llm" else r.get("rejected_llm_text"),
                     "facts": facts})
        print(f"{i:2d}/{len(cases)} {facts['recommendation']:<16} {r['source']:<8} {dt:5.1f}s")
    secs = [r["seconds"] for r in rows if r["fallback_reason"] != "LLM unavailable"]
    per = {rec: {"n": sum(r["recommendation"] == rec for r in rows),
                 "passed": sum(r["passed"] for r in rows if r["recommendation"] == rec)}
           for rec in sorted({r["recommendation"] for r in rows})}
    fail_kinds = Counter(f.split(":")[0].split('"')[0].strip() for r in rows for f in r["failures"])
    summary = {"what": "GENUINE run of the CARA explanation layer (Llama 3 via Ollama, LangChain) on simulated "
                       "what-if inputs; decisions from the deterministic rules",
               "date_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
               "model": explainer.model, "ollama_version": version, "machine": platform.platform(),
               "seed": SEED, "set": TAG, "cases": len(rows), "passed": sum(r["passed"] for r in rows),
               "pass_rate": round(sum(r["passed"] for r in rows) / len(rows), 3),
               "per_recommendation": per, "failure_kinds": dict(fail_kinds),
               "seconds_median": round(statistics.median(secs), 2), "seconds_max": round(max(secs), 2),
               "note": "Passing the automatic checks does not prove the wording is good or fully faithful; the "
                       "texts are saved for human review."}
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / f"llm_explanations_{TAG}.json").write_text(json.dumps({"summary": summary, "rows": rows}, indent=1),
                                               encoding="utf-8")
    md = [f"# LLM explanation evaluation, set {TAG} (genuine run)", "", f"- Model: `{summary['model']}`, Ollama "
          f"{version}, {summary['date_utc']}, seed {SEED}", f"- Inputs: simulated what-if values; decisions from "
          "the deterministic rules; nothing stored.", f"- **Passed all checks: {summary['passed']}/{summary['cases']}"
          f" ({summary['pass_rate']:.0%})**; others fell back to the template.",
          f"- Generation time: median {summary['seconds_median']} s, max {summary['seconds_max']} s.", "",
          "| Recommendation | Cases | LLM text passed |", "|---|---|---|"]
    md += [f"| {k} | {v['n']} | {v['passed']} |" for k, v in per.items()]
    md += ["", "Failure reasons (counts): " + (", ".join(f"{k} ({v})" for k, v in fail_kinds.items()) or "none"),
           "", summary["note"], "", "## Texts", ""]
    for r in rows:
        md.append(f"**{r['case']}. {r['recommendation']}** ({'passed' if r['passed'] else 'rejected: ' + '; '.join(r['failures']) or r['fallback_reason']}, {r['seconds']} s)")
        md += ["", f"> {r['text']}" if r["text"] else "> (no LLM text)", ""]
    (OUT / f"llm_explanations_{TAG}.md").write_text("\n".join(md), encoding="utf-8")
    print(json.dumps({k: summary[k] for k in ("cases", "passed", "pass_rate", "per_recommendation",
                                              "failure_kinds", "seconds_median", "seconds_max")}, indent=1))


if __name__ == "__main__":
    main()
