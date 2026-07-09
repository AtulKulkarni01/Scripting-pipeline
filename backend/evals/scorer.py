"""The shared segment scorer — one definition of "good", three consumers:
best-of-N selection (Stage 2), the gate's monotonic guard (Stage 3), and the
eval harness (Tier 2).

Scoring = deterministic filters first (disqualifying), then an LLM judge score.
"""

from pydantic import BaseModel

from backend.app.config import settings
from backend.app.enums import BlockType
from backend.app.schemas import Brief, PlannedSegment, SegmentDraft
from backend.pipeline.llm import complete_structured

# Anchored rubric: every score has a concrete description so the judge is not
# free-associating on a 1-5 scale. Kept segment-level here; the script-level
# rubric in judge.py extends it.
RUBRIC = """Score this class-script segment 1-5 on each dimension. Anchors:

level_fit      — 5: depth/vocabulary matches the audience split precisely;
                 3: mostly right, one patch too deep/shallow; 1: wrong audience.
teaching       — 5: problem-first, builds, lands its goal with a concrete example;
                 3: correct but enumerative; 1: a fact list, nothing taught.
tone           — 5: reads like a strong instructor speaking, specific and alive;
                 3: competent but flat; 1: generated-sounding, hedgy, listy.
pacing         — 5: est_minutes are realistic for the content; 3: one block off;
                 1: timing is fantasy.

Before scoring, find each dimension's weakest concrete moment (weakest_point
holds the worst). A 5 requires that hunt to come up empty — rare. The median
competent draft scores 3-4; differences between drafts matter more than
absolute niceness.
"""


class SegmentScore(BaseModel):
    level_fit: int
    teaching: int
    tone: int
    pacing: int
    weakest_point: str   # one sentence: the segment's biggest weakness


def deterministic_ok(draft: SegmentDraft, planned: PlannedSegment) -> tuple[bool, str]:
    """Hard filters — a candidate failing any of these is disqualified before
    the judge ever sees it."""
    block_sum = sum(b.est_minutes for b in draft.blocks)
    if abs(block_sum - planned.time_minutes) > max(2, planned.time_minutes * 0.25):
        return False, f"blocks sum to {block_sum:.0f} min vs budget {planned.time_minutes}"

    checkpoints = [b for b in draft.blocks if b.type == BlockType.CHECKPOINT]
    if len(checkpoints) < planned.checkpoint_count:
        return False, f"{len(checkpoints)} checkpoints vs {planned.checkpoint_count} planned"
    for cp in checkpoints:
        if not cp.choices or not any(c.startswith("[x] ") for c in cp.choices):
            return False, "checkpoint is not a well-formed MCQ (no [x] answer)"

    code_minutes = sum(b.est_minutes for b in draft.blocks
                       if b.type == BlockType.CODE_WALKTHROUGH)
    if planned.carries_code and abs(code_minutes - planned.code_minutes) > max(
            2, 0.25 * planned.code_minutes):
        return False, (f"code blocks total {code_minutes:.0f} min vs the plan's "
                       f"budget of {planned.code_minutes} min")
    if not planned.carries_code and code_minutes > 0:
        return False, "not planned to carry code but contains code"

    return True, "ok"


async def judge_segment(draft: SegmentDraft, brief: Brief) -> tuple[float, dict]:
    """LLM judge score for one segment: mean of the rubric dimensions."""
    text = _render(draft)
    prompt = (
        f"Audience: {brief.audience_split['beginner']}% beginner / "
        f"{brief.audience_split['advanced']}% advanced. Topic: {brief.topic}.\n\n"
        f"SEGMENT:\n{text}\n\n{RUBRIC}"
    )
    score = await complete_structured(
        "You are a strict evaluator of teaching material.",
        prompt, SegmentScore, model=settings.judge_model, temperature=0.0,
    )
    detail = score.model_dump()
    mean = (score.level_fit + score.teaching + score.tone + score.pacing) / 4
    return mean, detail


async def score_segment(
    draft: SegmentDraft, planned: PlannedSegment, brief: Brief
) -> tuple[float, dict]:
    """Full score: 0.0 + reason if disqualified, else judge mean + detail."""
    ok, reason = deterministic_ok(draft, planned)
    if not ok:
        return 0.0, {"disqualified": reason}
    return await judge_segment(draft, brief)


def _render(draft: SegmentDraft) -> str:
    parts = []
    for b in draft.blocks:
        head = f"[{b.type} · {b.est_minutes:g} min]"
        body = b.content
        if b.choices:
            body += "\n" + "\n".join(f"- {c}" for c in b.choices)
        parts.append(f"{head}\n{body}")
    return "\n\n".join(parts)
