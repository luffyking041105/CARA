# Llama 3 explanation layer: evaluation history and review (2026-12-07)

All runs below are **genuine generations**:
- Model `llama3:8b` (Ollama 0.40.21, LangChain `langchain-ollama` 1.2.0), temperature 0, seed 7.
- Laptop: RTX 3050 6 GB.
- Inputs are **simulated** what-if component values, labelled as such. The decision always comes from the
  deterministic rules, and nothing is stored.
- Each set has 30 cases: 6 for each of the 5 recommendations.

"Passed" means the LLM text passed every automatic check in `backend/app/explainer.py`, so it would be shown.
Rejected texts are replaced by the fixed template, so the driver never sees them.

**Who did the reading review.** The reading review below was done by the AI coding assistant (Claude) that built
this layer, **not by an independent human**. A human review of the saved texts is still recommended before the
results are cited.

| Run | Set (seed) | Prompt / checks | Passed checks | Found by reading the texts |
|---|---|---|---|---|
| 1 `run1_baseline` | dev (20261207) | first prompt | 23/30 | 7 rejections for not stating "Take Rest" or "Slow Down" exactly (paraphrased as "take a break"). 1 text **passed but was wrong**: it called ERS an "Engine Readiness Score". Most texts began with "Here's a friendly explanation:". |
| 2 `run2_dev` | dev | + glossary of terms, required opening, preamble removal, term-meaning check | 30/30 | About 9 texts **interpreted the self-reported mood** ("emotional distress", "reckless driving", "high-risk emotional state"). This is not allowed. |
| 3 `dev` | dev | + "say only: the driver reported feeling X"; mood-interpretation words blocked; whole-word matching (fixes "environ**mental**" being blocked) | 30/30 | No violations found. |
| 3 `heldout` | held-out (777) | same as run 3 dev | 30/30 | **2 violations passed the checks**: "Angry, which may impair their judgment and reaction time". As a result "impair", "judgment" and "reaction time" were blocked. This set has therefore influenced the checks and is no longer unbiased. |
| 4 `fresh` | new (9001) | final version | **28/30** | The 2 rejections are exactly that wording, caught and replaced by the template. In the 28 texts shown, no violations were found. |

**Generation time (final version):** median 1.8 s per explanation, maximum 4.1 s. The first call after start-up
takes about 50 s while the model loads.

## What this shows, and what it does not

- **The checks work as a safety net.** In every run, the recommendation shown to the driver was the one from the
  rules: either Llama's text stated it exactly, or the template was used.
- **The automatic checks are word lists and number matching, not understanding.**
  - Run 1 (the wrong meaning of ERS) and run 3 held-out (the mood interpretation) are both texts that passed the
    checks while breaking a rule.
  - New wordings can still slip through. A low rate of violations on 30 to 60 texts is not proof that there are
    none.
- **Remaining harmless oddities.** "which is a priority recommendation" appears in some "Slow Down" texts; it is
  meaningless but not wrong. Some "Take Rest" texts add "the driver needs to take a break", which matches the
  recommendation.
- **Each check was found by reading real outputs.** That is iterative tuning, which is why the final numbers are
  given on a set (`fresh`, seed 9001) that was not used for any change.

Files (`*.json` holds the facts, text, timing and failures of every case; `*.md` is readable):
- `llm_explanations_run1_baseline`, `llm_explanations_run2_dev`
- `llm_explanations_dev`, `llm_explanations_heldout`, `llm_explanations_fresh`

The `dev` and `heldout` reports were generated before "impair", "judgment" and "reaction time" were blocked.
