"""API routes. The HITL state machine lives HERE, not in the frontend:
approved segments are immutable, sign-off requires all segments approved,
export requires sign-off — all enforced with 409s.
"""

import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from backend.pipeline.generate import generate_segment
from backend.pipeline.run import render_markdown, run_pipeline
from backend.pipeline.validate import feasibility_warnings

from . import models
from .db import get_db
from .enums import EditAction, RegenScope, ScriptStatus, SegmentKind, SegmentStatus
from .schemas import (
    Brief, BriefOut, Candidate, PlannedSegment, RegenerateRequest, ScriptOut,
    SegmentDraft, SegmentEditRequest, SegmentOut, SessionPlan,
)

router = APIRouter()


# ---------- helpers ----------

def _get_or_404(db: Session, model, id_: uuid.UUID):
    obj = db.get(model, id_)
    if obj is None:
        raise HTTPException(404, f"{model.__name__} {id_} not found")
    return obj


def _script_feedback(db: Session, script_id: uuid.UUID) -> list[str]:
    """Feedback memory: every feedback note given on this script so far."""
    rows = (
        db.query(models.Edit)
        .filter(models.Edit.script_id == script_id,
                models.Edit.feedback_text.isnot(None))
        .order_by(models.Edit.created_at)
        .all()
    )
    return [r.feedback_text for r in rows if r.feedback_text]


def _segment_to_draft(seg: models.Segment) -> SegmentDraft:
    return SegmentDraft(
        kind=seg.kind, agenda_item=seg.agenda_item,
        time_minutes=seg.time_minutes, rationale=seg.rationale,
        blocks=seg.blocks,
    )


def _apply_draft(seg: models.Segment, draft: SegmentDraft,
                 candidates: list[Candidate]) -> None:
    seg.blocks = [b.model_dump(mode="json") for b in draft.blocks]
    seg.rationale = draft.rationale
    seg.candidates = [c.model_dump(mode="json") for c in candidates]
    seg.status = SegmentStatus.GENERATED


# ---------- briefs ----------

@router.post("/briefs", response_model=BriefOut, status_code=201)
def create_brief(brief: Brief, db: Session = Depends(get_db)):
    warnings = feasibility_warnings(brief)
    row = models.Brief(
        **brief.model_dump(),
        warnings=[w.model_dump() for w in warnings],
        proceeded_despite_warnings=bool(warnings),
    )
    db.add(row)
    db.commit()
    return BriefOut(id=row.id, warnings=warnings, **brief.model_dump())


@router.post("/briefs/{brief_id}/generate", response_model=ScriptOut)
async def generate_script(brief_id: uuid.UUID, db: Session = Depends(get_db)):
    brief_row = _get_or_404(db, models.Brief, brief_id)
    brief = Brief.model_validate({
        k: getattr(brief_row, k)
        for k in ("topic", "agenda", "audience_split", "duration_minutes",
                  "content_code_ratio", "topics_covered")
    })

    result = await run_pipeline(brief)

    version = 1 + len(brief_row.scripts)
    script = models.Script(
        brief_id=brief_id, version=version, status=ScriptStatus.IN_REVIEW,
        session_plan=result.plan.model_dump(mode="json"),
        quality_report=(result.quality_report.model_dump(mode="json")
                        if result.quality_report else None),
    )
    db.add(script)
    db.flush()

    for pos, (draft, cands) in enumerate(zip(result.segments, result.candidates)):
        db.add(models.Segment(
            script_id=script.id, position=pos, kind=draft.kind,
            agenda_item=draft.agenda_item, time_minutes=draft.time_minutes,
            rationale=draft.rationale,
            blocks=[b.model_dump(mode="json") for b in draft.blocks],
            candidates=[c.model_dump(mode="json") for c in cands],
            annotations=result.annotations.get(pos, []),
        ))
    db.commit()
    return get_script(script.id, db)


# ---------- scripts & segments ----------

@router.get("/scripts/{script_id}", response_model=ScriptOut)
def get_script(script_id: uuid.UUID, db: Session = Depends(get_db)):
    script = _get_or_404(db, models.Script, script_id)
    return ScriptOut(
        id=script.id, brief_id=script.brief_id, version=script.version,
        status=script.status, quality_report=script.quality_report,
        segments=[SegmentOut.model_validate(s) for s in script.segments],
    )


@router.post("/scripts/{script_id}/segments/{segment_id}/regenerate",
             response_model=list[SegmentOut])
async def regenerate_segment(
    script_id: uuid.UUID, segment_id: uuid.UUID,
    req: RegenerateRequest, db: Session = Depends(get_db),
):
    script = _get_or_404(db, models.Script, script_id)
    if script.status == ScriptStatus.APPROVED:
        raise HTTPException(409, "script is signed off — nothing may change")
    target = _get_or_404(db, models.Segment, segment_id)
    if target.status == SegmentStatus.APPROVED:
        raise HTTPException(409, "approved segments are immutable")

    brief_row = script.brief
    brief = Brief.model_validate({
        k: getattr(brief_row, k)
        for k in ("topic", "agenda", "audience_split", "duration_minutes",
                  "content_code_ratio", "topics_covered")
    })
    plan = SessionPlan.model_validate(script.session_plan)

    # Blast radius: the target, plus (opt-in) every unapproved, unedited segment.
    targets = [target]
    if req.scope == RegenScope.ALL_UNAPPROVED:
        targets += [
            s for s in script.segments
            if s.id != target.id and s.status == SegmentStatus.GENERATED
        ]

    feedback = _script_feedback(db, script_id)
    if req.feedback:
        feedback = feedback + [req.feedback]

    changed: list[models.Segment] = []
    for seg in targets:
        planned = plan.segments[seg.position]
        prev = plan.segments[seg.position - 1].goal if seg.position > 0 else "start of class"
        before = _segment_to_draft(seg)
        draft, cands = await generate_segment(
            brief, plan, planned, prev, feedback=feedback or None,
        )
        _apply_draft(seg, draft, cands)
        db.add(models.Edit(
            script_id=script_id, segment_id=seg.id,
            action=EditAction.REGENERATE, scope=req.scope,
            feedback_text=req.feedback or None,
            before=before.model_dump(mode="json"),
            after=draft.model_dump(mode="json"),
        ))
        changed.append(seg)

    db.commit()
    return [SegmentOut.model_validate(s) for s in changed]


@router.patch("/scripts/{script_id}/segments/{segment_id}", response_model=SegmentOut)
def edit_segment(
    script_id: uuid.UUID, segment_id: uuid.UUID,
    req: SegmentEditRequest, db: Session = Depends(get_db),
):
    script = _get_or_404(db, models.Script, script_id)
    if script.status == ScriptStatus.APPROVED:
        raise HTTPException(409, "script is signed off — nothing may change")
    seg = _get_or_404(db, models.Segment, segment_id)
    if seg.status == SegmentStatus.APPROVED:
        raise HTTPException(409, "approved segments are immutable")

    before = _segment_to_draft(seg)
    seg.blocks = [b.model_dump(mode="json") for b in req.blocks]
    if req.time_minutes is not None:
        seg.time_minutes = req.time_minutes
    seg.status = SegmentStatus.EDITED

    db.add(models.Edit(
        script_id=script_id, segment_id=seg.id,
        action=EditAction.MANUAL_EDIT,
        before=before.model_dump(mode="json"),
        after=_segment_to_draft(seg).model_dump(mode="json"),
    ))
    db.commit()
    return SegmentOut.model_validate(seg)


@router.post("/scripts/{script_id}/segments/{segment_id}/approve",
             response_model=SegmentOut)
def approve_segment(script_id: uuid.UUID, segment_id: uuid.UUID,
                    db: Session = Depends(get_db)):
    seg = _get_or_404(db, models.Segment, segment_id)
    seg.status = SegmentStatus.APPROVED
    db.commit()
    return SegmentOut.model_validate(seg)


@router.post("/scripts/{script_id}/approve", response_model=ScriptOut)
def approve_script(script_id: uuid.UUID, db: Session = Depends(get_db)):
    script = _get_or_404(db, models.Script, script_id)
    unapproved = [s.position for s in script.segments
                  if s.status != SegmentStatus.APPROVED]
    if unapproved:
        raise HTTPException(
            409, f"segments not yet approved: positions {unapproved}")
    script.status = ScriptStatus.APPROVED
    script.approved_at = datetime.now(timezone.utc)
    db.commit()
    return get_script(script_id, db)


@router.get("/scripts/{script_id}/export")
def export_script(script_id: uuid.UUID, db: Session = Depends(get_db)):
    script = _get_or_404(db, models.Script, script_id)
    if script.status != ScriptStatus.APPROVED:
        raise HTTPException(409, "only signed-off scripts can be exported")

    from backend.pipeline.run import PipelineResult  # local import: only for typing
    brief_row = script.brief
    brief = Brief.model_validate({
        k: getattr(brief_row, k)
        for k in ("topic", "agenda", "audience_split", "duration_minutes",
                  "content_code_ratio", "topics_covered")
    })
    drafts = [_segment_to_draft(s) for s in script.segments]
    result = PipelineResult(
        plan=SessionPlan.model_validate(script.session_plan),
        segments=drafts, candidates=[], quality_report=None,
    )
    return {"markdown": render_markdown(result, brief)}
