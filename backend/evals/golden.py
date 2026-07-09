"""Tier 3 — comparison against real human-authored scripts (the corpus golden
set, rating >= 4.9). Blind pairwise 'which was written by a human instructor?'
run in both orders. Honest expectation: humans should win; the metric is HOW
OFTEN the judge can tell — indistinguishability is the bar.
"""

import json
from pathlib import Path

from backend.app.schemas import Brief, SegmentDraft
from backend.evals.judge import pairwise
from backend.pipeline.gate import _render_script

GOLDEN = Path(__file__).resolve().parents[1] / "corpus" / "data" / "golden.json"


def _best_golden_match(topic: str) -> dict | None:
    if not GOLDEN.exists():
        return None
    scripts = json.loads(GOLDEN.read_text(encoding="utf-8"))
    words = set(topic.lower().split())
    scored = [
        (len(words & set((s["topic"] or "").lower().split())), s) for s in scripts
    ]
    scored.sort(key=lambda p: (-p[0], -p[1]["rating"]))
    return scored[0][1] if scored and scored[0][0] > 0 else (scored[0][1] if scored else None)


def _render_golden(script: dict) -> str:
    return "\n\n".join(
        f"[{c['title']} · {c['minutes']:g} min]\n{c['body']}" for c in script["cards"]
    )


async def golden_eval(brief: Brief, segments: list[SegmentDraft]) -> dict:
    golden = _best_golden_match(brief.topic)
    if golden is None:
        return {"available": False, "reason": "no golden script found"}

    generated_text = _render_script(segments)
    verdict = await pairwise(
        generated_text, _render_golden(golden)[:12000],
        "One of these class scripts was written by a human instructor, the other "
        "was machine-generated. Which one (A or B) was written by the HUMAN?",
    )
    return {
        "available": True,
        "golden_topic": golden["topic"],
        "golden_rating": golden["rating"],
        # judge said the generated text (A) is the human one -> indistinguishable win
        "generated_mistaken_for_human": verdict == "A",
        "verdict": verdict,
    }
