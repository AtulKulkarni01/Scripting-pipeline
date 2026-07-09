"""Stage 3 — the Quality Gate. The core of the pipeline.

CHECK -> VERIFY -> CRITIQUE -> REVISE -> RE-VERIFY -> REPORT

Order matters: cheap deterministic facts first, model judgment last, and the
critic receives the facts so it never wastes attention on what arithmetic
already proved. Revision is monotonic: a revised segment must beat the
incumbent under the shared scorer or the incumbent is kept.
"""

from pathlib import Path
from pydantic import BaseModel

from backend.app.config import settings
from backend.app.enums import GateActionType, GateVerdict, Severity
from backend.app.schemas import Brief, SegmentDraft, SessionPlan
from backend.evals.deterministic import run_checks
from backend.evals.scorer import judge_segment
from .generate import generate_segment
from .llm import complete_structured
from .verify import verify_code

PROMPTS = Path(__file__).parent / "prompts"
CRITIQUE_TMPL = (PROMPTS / "critique.txt").read_text(encoding="utf-8")


class Defect(BaseModel):
    segment_position: int
    severity: Severity
    quote: str                      # exact text from the draft — no quote, no defect
    issue: str
    fix_instruction: str
    related_segment: int | None = None
    plan_level: bool = False


class CritiqueReport(BaseModel):
    defects: list[Defect]
    overall_note: str


class GateAction(BaseModel):
    segment_position: int
    defect: str
    action: GateActionType
    detail: str = ""


class QualityReport(BaseModel):
    checks: list[dict]              # Tier-1 results
    code_blocks_changed: int
    defects_found: int
    actions: list[GateAction]
    verdict: GateVerdict


async def run_gate(
    brief: Brief, plan: SessionPlan, segments: list[SegmentDraft]
) -> tuple[list[SegmentDraft], QualityReport, dict[int, list[dict]]]:
    """Run the gate over freshly generated segments (mutates code blocks via
    VERIFY). Returns (segments, report, annotations_by_position)."""
    annotations: dict[int, list[dict]] = {}
    actions: list[GateAction] = []

    # CHECK — free structural facts.
    checks = run_checks(brief, segments)

    # VERIFY — LLM code review with auto-fix.
    changed = await verify_code(segments)

    # CRITIQUE — one whole-script read, facts injected.
    known_facts = "\n".join(
        f"- {c.name}: {'PASS' if c.passed else 'FAIL'} ({c.detail})" for c in checks
    )
    if changed:
        known_facts += f"\n- code verification: {changed} block(s) already fixed/flagged"

    critique = await complete_structured(
        "You are an exacting reviewer of teaching material.",
        CRITIQUE_TMPL.format(
            topic=brief.topic,
            beginner=brief.audience_split["beginner"],
            advanced=brief.audience_split["advanced"],
            duration=brief.duration_minutes,
            content=brief.content_code_ratio["content"],
            code=brief.content_code_ratio["code"],
            topics_covered=", ".join(brief.topics_covered) or "nothing",
            known_facts=known_facts,
            script_text=_render_script(segments),
        ),
        CritiqueReport,
        temperature=0.2,
    )

    # Evidence rule: a defect whose quote isn't actually in the draft is discarded.
    script_text = _render_script(segments)
    defects = [d for d in critique.defects if d.quote.strip()[:60] in script_text]

    # REVISE — major, segment-level defects only; monotonic.
    for defect in defects:
        pos = defect.segment_position
        if not 0 <= pos < len(segments):
            continue

        if defect.plan_level:
            actions.append(GateAction(
                segment_position=pos, defect=defect.issue,
                action=GateActionType.ESCALATED, detail="plan-level; needs human/time-budget decision",
            ))
            _annotate(annotations, pos, defect)
            continue

        if defect.severity == Severity.MINOR:
            actions.append(GateAction(
                segment_position=pos, defect=defect.issue, action=GateActionType.ANNOTATED))
            _annotate(annotations, pos, defect)
            continue

        # Major: regenerate under the monotonic guard.
        incumbent = segments[pos]
        inc_score, _ = await judge_segment(incumbent, brief)
        prev = plan.segments[pos - 1].goal if pos > 0 else "start of class"
        revised, _ = await generate_segment(
            brief, plan, plan.segments[pos], prev,
            feedback=[f"Reviewer defect: {defect.issue}. Fix: {defect.fix_instruction}"],
            incumbent=(incumbent, inc_score),
        )
        if revised is incumbent:
            actions.append(GateAction(
                segment_position=pos, defect=defect.issue,
                action=GateActionType.KEPT_INCUMBENT, detail="no candidate beat the current version",
            ))
            _annotate(annotations, pos, defect)
        else:
            segments[pos] = revised
            actions.append(GateAction(
                segment_position=pos, defect=defect.issue, action=GateActionType.REVISED))

    # RE-VERIFY — re-check whatever changed (cheap: checks are free, verify
    # only re-reads code). Run on the whole script for simplicity at this size.
    revised_any = any(a.action == GateActionType.REVISED for a in actions)
    if revised_any:
        checks = run_checks(brief, segments)
        changed += await verify_code(segments)

    verdict = GateVerdict.CLEAN
    if actions:
        verdict = GateVerdict.REVISED if revised_any else GateVerdict.NEEDS_ATTENTION
    if annotations or not all(c.passed for c in checks):
        verdict = GateVerdict.NEEDS_ATTENTION

    report = QualityReport(
        checks=[c.model_dump() for c in checks],
        code_blocks_changed=changed,
        defects_found=len(defects),
        actions=actions,
        verdict=verdict,
    )
    return segments, report, annotations


def _annotate(annotations: dict[int, list[dict]], pos: int, defect: Defect) -> None:
    annotations.setdefault(pos, []).append({
        "severity": defect.severity.value,
        "issue": defect.issue,
        "quote": defect.quote,
        "suggestion": defect.fix_instruction,
    })


def _render_script(segments: list[SegmentDraft]) -> str:
    parts = []
    for i, seg in enumerate(segments):
        header = f"=== segment {i} [{seg.kind}] {seg.agenda_item or ''} ({seg.time_minutes} min) ==="
        blocks = []
        for b in seg.blocks:
            body = b.content
            if b.choices:
                body += "\n" + "\n".join(f"- {c}" for c in b.choices)
            blocks.append(f"[{b.type} · {b.est_minutes:g} min]\n{body}")
        parts.append(header + "\n" + "\n\n".join(blocks))
    return "\n\n".join(parts)
