"""Does CARA use the driver's name naturally? (GENUINE results; needs Ollama + llama3:8b.)

For seeded random test scenarios it plays a conversation the way the app does: the fixed welcome greets the driver by
name, then the briefing, then a fixed list of driver messages (one asks "do you know my name?"). Every reply is
recorded with whether it contains the name, so a person can read how natural it sounds.

What "natural" means here (the user's request, 2026-12-09): the name in the welcome, when the driver asks, and only now
and then otherwise; never in most replies and never in consecutive replies.

Run from the repository root:
    python backend/evaluation/name_eval.py 701 10 fresh        # first seed, count, tag
"""

from __future__ import annotations

import json
import re
import statistics
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.conversation import Conversation  # noqa: E402
from app.main import build_demo_snapshot  # noqa: E402
from app.services import jsonable  # noqa: E402
from cara_core.random_scenario import random_scenario  # noqa: E402

OUT = ROOT / "evaluation" / "reports"
FIRST = int(sys.argv[1]) if len(sys.argv) > 1 else 701
COUNT = int(sys.argv[2]) if len(sys.argv) > 2 else 10
TAG = sys.argv[3] if len(sys.argv) > 3 else "dev"
NAME = "Asha"
WELCOME = (f"Hey {NAME}, welcome aboard! I'm CARA, your co-pilot and driving buddy for this trip. "
           "Let me assess the situation.")
DRIVER = [
    "Hey CARA, how's it going?",
    "Why are you telling me that?",
    "I just got back from visiting my sister, it was a really nice weekend.",
    "Do you know my name?",
    "Tell me a joke.",
    "It's late and I'm driving alone, feels a bit lonely.",
    "How are my brakes doing?",
    "Thanks, you're good company.",
]


def has_name(text: str) -> bool:
    return re.search(r"(?<!\w)" + NAME + r"(?!\w)", text) is not None


def main() -> None:
    conv = Conversation.from_env()
    if conv._generate is None:
        sys.exit("LLM disabled or langchain-ollama missing")
    rows = []
    for seed in range(FIRST, FIRST + COUNT):
        sc = random_scenario(seed)
        facts = jsonable(build_demo_snapshot(**sc["params"], driver_mode="reported+model")["explanation_facts"])
        messages = [{"role": "assistant", "content": WELCOME}]
        t = time.perf_counter()
        b = conv.briefing(facts, NAME)
        rows.append({"seed": seed, "turn": "briefing", "driver": None, "reply": b["reply"], "source": b["source"],
                     "name": has_name(b["reply"]), "s": round(time.perf_counter() - t, 2)})
        messages.append({"role": "assistant", "content": b["reply"]})
        for i, msg in enumerate(DRIVER, 1):
            messages.append({"role": "user", "content": msg})
            t = time.perf_counter()
            r = conv.chat(messages, facts, NAME)
            rows.append({"seed": seed, "turn": i, "driver": msg, "reply": r["reply"], "source": r["source"],
                         "name": has_name(r["reply"]), "s": round(time.perf_counter() - t, 2)})
            messages.append({"role": "assistant", "content": r["reply"]})
        print(f"seed {seed}: name in {sum(x['name'] for x in rows if x['seed'] == seed)} of {len(DRIVER) + 1} replies",
              flush=True)

    chats = [r for r in rows if r["turn"] != "briefing"]
    asked = [r for r in chats if r["driver"] == "Do you know my name?"]
    other = [r for r in chats if r["driver"] != "Do you know my name?"]
    consecutive = 0
    for seed in range(FIRST, FIRST + COUNT):
        seq = [r["name"] for r in rows if r["seed"] == seed]
        consecutive += sum(1 for a, b in zip(seq, seq[1:]) if a and b)
    summary = {
        "tag": TAG, "seeds": [FIRST, FIRST + COUNT - 1], "name": NAME, "conversations": COUNT,
        "replies": len(rows),
        "briefings_with_name": sum(r["name"] for r in rows if r["turn"] == "briefing"),
        "asked_my_name_answered_with_name": f"{sum(r['name'] for r in asked)}/{len(asked)}",
        "other_chat_replies_with_name": f"{sum(r['name'] for r in other)}/{len(other)}",
        "consecutive_replies_both_with_name": consecutive,
        "median_s": statistics.median(r["s"] for r in rows), "model": conv.model,
        "run_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / f"name_use_{TAG}.json").write_text(json.dumps({"summary": summary, "rows": rows}, indent=1,
                                                         ensure_ascii=False), encoding="utf-8")
    lines = [f"# Driver's name in CARA's replies: {TAG}", "", "Genuine Llama 3 run (not edited). The welcome line is "
             f"the app's fixed text and greets the driver as {NAME}; every reply after it is listed below.", "",
             "```", json.dumps(summary, indent=1), "```", ""]
    for seed in range(FIRST, FIRST + COUNT):
        lines += [f"## Seed {seed}", "", f"- **CARA (fixed welcome):** {WELCOME}"]
        for r in [x for x in rows if x["seed"] == seed]:
            if r["driver"]:
                lines.append(f"- **Driver:** {r['driver']}")
            mark = " **[name]**" if r["name"] else ""
            lines.append(f"- **CARA** ({r['source']}){mark}: {r['reply']}")
        lines.append("")
    (OUT / f"name_use_{TAG}.md").write_text("\n".join(lines), encoding="utf-8")
    print(json.dumps(summary, indent=1))


if __name__ == "__main__":
    main()
