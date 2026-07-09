"""Tier 2 — script-level LLM-as-judge with reliability guards.

Guards: anchored rubric, judge sees only brief + script, pairwise comparisons
run in both orders (position bias), calibration probes (a deliberately damaged
script must score lower than the original, or the judge run is flagged).
"""

from pydantic import BaseModel

from backend.app.config import settings
from backend.app.schemas import Brief, SegmentDraft
from backend.pipeline.gate import _render_script
from backend.pipeline.llm import complete_structured

RUBRIC = """Score this class script 1-5 per dimension. Anchors:

coverage       — 5: every agenda item taught to its promised depth; 3: all present,
                 one shallow; 1: items missing or token coverage.
level_fit      — 5: depth, vocabulary and assumed background match the audience
                 split throughout; 3: one mismatched patch; 1: wrong audience.
flow           — 5: concepts build, transitions carry meaning, callbacks used;
                 3: ordered but seams show; 1: disconnected sections.
tone           — 5: a strong instructor's spoken voice, specific and alive;
                 3: competent but flat; 1: generated-sounding boilerplate.
accuracy       — 5: technically correct incl. code claims; 3: minor imprecision;
                 1: a real error a student would absorb.
pacing         — 5: block timings are deliverable; 3: one segment unrealistic;
                 1: timing is fantasy.

SCORING PROCEDURE — follow in order:
1. First, for EVERY dimension, hunt for the weakest concrete evidence in the
   script (quote it to yourself). Every script has weakest points; find them.
2. A dimension scores 5 ONLY if your hunt found nothing a strong human editor
   would change. If you found anything, the score is 4 at most.
3. Calibration: the median competent generated script lands 3-4 overall. A
   straight-5 verdict is almost always a failed hunt, not a perfect script.
4. Check flow concretely: do segments reference what earlier segments actually
   established, and are checkpoints present at sensible intervals? Missing
   checkpoints or broken ordering caps flow at 2.
5. Put the single most damaging finding in biggest_weakness — it must name a
   specific segment and quote or paraphrase the offending text, never "none".
"""


class ScriptScore(BaseModel):
    coverage: int
    level_fit: int
    flow: int
    tone: int
    accuracy: int
    pacing: int
    biggest_weakness: str

    def mean(self) -> float:
        dims = [self.coverage, self.level_fit, self.flow,
                self.tone, self.accuracy, self.pacing]
        return sum(dims) / len(dims)

    def min_dim(self) -> int:
        return min(self.coverage, self.level_fit, self.flow,
                   self.tone, self.accuracy, self.pacing)


class PairwiseVerdict(BaseModel):
    winner: str          # "A" or "B"
    reason: str


async def judge_script(brief: Brief, segments: list[SegmentDraft]) -> ScriptScore:
    prompt = (
        f"BRIEF: topic {brief.topic}; audience {brief.audience_split['beginner']}% "
        f"beginner / {brief.audience_split['advanced']}% advanced; "
        f"{brief.duration_minutes} min; already covered: "
        f"{', '.join(brief.topics_covered) or 'nothing'}.\n\n"
        f"SCRIPT:\n{_render_script(segments)}\n\n{RUBRIC}"
    )
    return await complete_structured(
        "You are a strict evaluator of teaching material.",
        prompt, ScriptScore, model=settings.judge_model_script, temperature=0.0,
    )


async def pairwise(text_a: str, text_b: str, question: str) -> str:
    """Blind pairwise comparison run in BOTH orders. Returns 'A', 'B' or 'tie'
    (tie = the judge contradicted itself across orders — position bias)."""
    async def ask(first: str, second: str) -> str:
        verdict = await complete_structured(
            "You compare two class scripts. Answer strictly from the texts. "
            "Base your verdict on concrete evidence: what knowledge each script "
            "ASSUMES without explaining, the sophistication of its code, and how "
            "much foundation it lays — not on tone or politeness.",
            f"{question}\n\n=== SCRIPT A ===\n{first}\n\n=== SCRIPT B ===\n{second}",
            PairwiseVerdict, model=settings.judge_model_script, temperature=0.0,
        )
        return verdict.winner

    first_run = await ask(text_a, text_b)
    second_run = await ask(text_b, text_a)          # swapped
    # Consistent iff the same underlying text wins both orders.
    if first_run == "A" and second_run == "B":
        return "A"
    if first_run == "B" and second_run == "A":
        return "B"
    return "tie"


def damage_script(segments: list[SegmentDraft]) -> list[SegmentDraft]:
    """Calibration probe: a deliberately damaged copy. The damage must be
    unambiguous even on short scripts, or the probe measures noise instead of
    the judge: reverse the teaching order (concepts used before introduced),
    strip checkpoints AND transitions (no comprehension checks, no connective
    tissue), and reverse block order inside each middle segment."""
    damaged = [s.model_copy(deep=True) for s in segments]
    damaged[1:-1] = list(reversed(damaged[1:-1]))
    for i, seg in enumerate(damaged):
        seg.blocks = [b for b in seg.blocks
                      if b.type not in ("checkpoint", "transition")]
        if 0 < i < len(damaged) - 1:
            seg.blocks = list(reversed(seg.blocks))
    return damaged


async def calibration_ok(brief: Brief, segments: list[SegmentDraft]) -> tuple[bool, dict]:
    """Judge sanity check: the judge must prefer the original over a
    deliberately damaged copy. Pairwise rather than absolute scores — LLM
    judges discriminate far better in comparisons than on 1-5 scales, and the
    both-orders protocol already controls position bias."""
    verdict = await pairwise(
        _render_script(segments),
        _render_script(damage_script(segments)),
        "One of these scripts has been deliberately damaged (teaching order "
        "scrambled, comprehension checks removed). Which (A or B) is the "
        "INTACT, better-structured teaching script?",
    )
    return verdict == "A", {"probe_verdict": verdict, "expected": "A"}
