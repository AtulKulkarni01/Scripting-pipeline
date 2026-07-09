"""Stage 1b — the planning call.

The brief's constraints are global (duration, code ratio) but segments are
generated independently, so the plan divides the budgets up front: each segment
gets a time box, a code/no-code assignment, checkpoint counts and callbacks.
Downstream generation only has to hit its local quota for the global numbers
to land by construction.
"""

from pathlib import Path

from backend.app.config import settings
from backend.app.enums import SegmentKind
from backend.app.schemas import Brief, SessionPlan
from .llm import complete_structured

PROMPTS = Path(__file__).parent / "prompts"
PERSONA = (PROMPTS / "persona.txt").read_text(encoding="utf-8")


async def make_plan(brief: Brief) -> SessionPlan:
    prompt = (PROMPTS / "plan.txt").read_text(encoding="utf-8").format(
        topic=brief.topic,
        agenda="; ".join(brief.agenda),
        beginner=brief.audience_split["beginner"],
        advanced=brief.audience_split["advanced"],
        duration=brief.duration_minutes,
        content=brief.content_code_ratio["content"],
        code=brief.content_code_ratio["code"],
        topics_covered=", ".join(brief.topics_covered) or "nothing — first session",
        opening_min=settings.opening_minutes,
        closing_min=settings.closing_minutes,
        checkpoint_every=settings.checkpoint_every_minutes,
        code_target=round(
            brief.content_code_ratio["code"] / 100
            * (brief.duration_minutes
               - brief.duration_minutes // settings.checkpoint_every_minutes
               - 0.5 * (len(brief.agenda) + 2))
        ),
    )
    plan = await complete_structured(PERSONA, prompt, SessionPlan, temperature=0.4)
    _rebalance_time(plan, brief.duration_minutes)
    _rebalance_code(plan, brief)
    return plan


def _teachable_minutes(seg) -> float:
    """Minutes of a segment that are narration+code (the ratio denominator):
    time box minus checkpoints (~1 min each) and the transition (~0.5)."""
    return max(0.0, seg.time_minutes - seg.checkpoint_count - 0.5)


def _rebalance_code(plan: SessionPlan, brief: Brief) -> None:
    """Deterministically enforce the brief's code ratio on the plan's
    code_minutes — the same philosophy as _rebalance_time: the model chooses
    WHERE code teaches best; arithmetic makes the total land."""
    target = round(brief.content_code_ratio["code"] / 100
                   * sum(_teachable_minutes(s) for s in plan.segments))
    for seg in plan.segments:                       # cap to what fits
        seg.code_minutes = min(seg.code_minutes, int(_teachable_minutes(seg)))
    current = sum(s.code_minutes for s in plan.segments)

    if target == 0:
        for seg in plan.segments:
            seg.code_minutes = 0
        return
    if current == 0:
        # Model allocated no code but the brief wants some: give it to the
        # longest agenda segment.
        best = max((s for s in plan.segments if s.kind == SegmentKind.AGENDA_ITEM),
                   key=lambda s: s.time_minutes)
        best.code_minutes = min(target, int(_teachable_minutes(best)))
        current = best.code_minutes

    factor = target / current
    carriers = [s for s in plan.segments if s.code_minutes > 0]
    for seg in carriers:
        seg.code_minutes = max(1, min(round(seg.code_minutes * factor),
                                      int(_teachable_minutes(seg))))
    drift = target - sum(s.code_minutes for s in plan.segments)
    if drift:
        # Absorb remainder in carriers with headroom, largest first.
        for seg in sorted(carriers, key=lambda s: -_teachable_minutes(s)):
            room = int(_teachable_minutes(seg)) - seg.code_minutes
            take = max(-seg.code_minutes + 1, min(drift, room))
            seg.code_minutes += take
            drift -= take
            if drift == 0:
                break


def _rebalance_time(plan: SessionPlan, duration: int) -> None:
    """The model usually sums time correctly; when it drifts, fix it in code
    rather than re-prompting — proportional scale, largest segment absorbs
    the rounding remainder."""
    total = sum(s.time_minutes for s in plan.segments)
    if total == duration or total == 0:
        return
    factor = duration / total
    for seg in plan.segments:
        seg.time_minutes = max(1, round(seg.time_minutes * factor))
    drift = duration - sum(s.time_minutes for s in plan.segments)
    largest = max(plan.segments, key=lambda s: s.time_minutes)
    largest.time_minutes += drift
