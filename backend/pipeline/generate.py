"""Stage 2 — segment generation with best-of-N selection.

Each segment: K candidates generated concurrently, scored by the shared scorer
(evals/scorer.py), winner ships, losers are kept so the reviewer can swap them in.
"""

import asyncio
from pathlib import Path

from backend.app.config import settings
from backend.app.enums import SegmentKind
from backend.app.schemas import Brief, Candidate, PlannedSegment, SegmentDraft, SessionPlan
from backend.corpus.exemplars import exemplars_for, format_exemplars
from backend.evals.scorer import score_segment
from .llm import complete_structured

PROMPTS = Path(__file__).parent / "prompts"
PERSONA = (PROMPTS / "persona.txt").read_text(encoding="utf-8")
SEGMENT_TMPL = (PROMPTS / "segment.txt").read_text(encoding="utf-8")


def build_segment_prompt(
    brief: Brief,
    plan: SessionPlan,
    planned: PlannedSegment,
    prev_summary: str,
    feedback: list[str] | None = None,
) -> str:
    plan_summary = "\n".join(
        f"  {i+1}. [{s.kind}] {s.agenda_item or s.kind} — {s.time_minutes} min"
        f"{f' · {s.code_minutes} min live code' if s.carries_code else ''} — {s.goal}"
        for i, s in enumerate(plan.segments)
    )
    feedback_section = ""
    if feedback:
        feedback_section = (
            "INSTRUCTOR FEEDBACK on this script so far — apply every item that is "
            "relevant to this segment:\n" + "\n".join(f"- {f}" for f in feedback)
        )
    exemplar_section = format_exemplars(exemplars_for(brief.topic))

    return SEGMENT_TMPL.format(
        topic=brief.topic,
        beginner=brief.audience_split["beginner"],
        advanced=brief.audience_split["advanced"],
        topics_covered=", ".join(brief.topics_covered) or "nothing — first session",
        narrative_arc=plan.narrative_arc,
        plan_summary=plan_summary,
        kind=planned.kind,
        agenda_item=planned.agenda_item or planned.kind,
        goal=planned.goal,
        time_minutes=planned.time_minutes,
        code_minutes=planned.code_minutes,
        checkpoint_count=planned.checkpoint_count,
        callbacks=", ".join(planned.callbacks) or "none",
        prev_summary=prev_summary,
        feedback_section=feedback_section,
        exemplar_section=exemplar_section,
    )


def _k_for(planned: PlannedSegment) -> int:
    """Opening and code-carrying segments are high-stakes: they get more candidates."""
    if planned.kind == SegmentKind.OPENING or planned.carries_code:
        return settings.candidates_high_stakes
    return settings.candidates_default


async def generate_segment(
    brief: Brief,
    plan: SessionPlan,
    planned: PlannedSegment,
    prev_summary: str,
    feedback: list[str] | None = None,
    incumbent: tuple[SegmentDraft, float] | None = None,
) -> tuple[SegmentDraft, list[Candidate]]:
    """Generate K candidates, score them, return (winner, losers).

    If `incumbent` is given (gate revision / instructor regen), the incumbent
    competes too: a new draft only replaces it by scoring strictly higher —
    the monotonic guard.
    """
    prompt = build_segment_prompt(brief, plan, planned, prev_summary, feedback)

    k = _k_for(planned)
    drafts = await asyncio.gather(
        *[complete_structured(PERSONA, prompt, SegmentDraft, temperature=0.8)
          for _ in range(k)],
        return_exceptions=True,
    )
    drafts = [d for d in drafts if isinstance(d, SegmentDraft)]
    if not drafts:
        raise RuntimeError(f"all {k} candidates failed for segment {planned.agenda_item}")

    scores = await asyncio.gather(*[score_segment(d, planned, brief) for d in drafts])

    entries = sorted(
        zip(drafts, scores), key=lambda pair: pair[1][0], reverse=True
    )
    (winner, (win_score, win_detail)), losers = entries[0], entries[1:]

    if incumbent is not None:
        inc_draft, inc_score = incumbent
        if win_score <= inc_score:
            # Monotonic guard: nothing beat the current version — keep it.
            losers = entries
            winner, win_score, win_detail = inc_draft, inc_score, {"kept_incumbent": True}

    candidates = [
        Candidate(blocks=d.blocks, rationale=d.rationale, score=s, score_detail=det)
        for d, (s, det) in losers
    ]
    winner.time_minutes = planned.time_minutes  # budget is the plan's, not the model's
    return winner, candidates


async def generate_all_segments(
    brief: Brief, plan: SessionPlan
) -> list[tuple[SegmentDraft, list[Candidate]]]:
    """All segments concurrently. prev_summary uses the plan's goals (already
    known), so segments don't need to wait on each other's content."""
    tasks = []
    for i, planned in enumerate(plan.segments):
        prev = plan.segments[i - 1].goal if i > 0 else "start of class"
        tasks.append(generate_segment(brief, plan, planned, prev))
    return list(await asyncio.gather(*tasks))
