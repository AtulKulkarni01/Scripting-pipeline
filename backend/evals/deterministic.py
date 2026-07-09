"""Tier 1 — deterministic structural checks. Pure arithmetic over the block
structure; no LLM. Used by the eval harness and run in-pipeline as the gate's
CHECK step.
"""

from pydantic import BaseModel

from backend.app.config import settings
from backend.app.enums import BlockType, SegmentKind
from backend.app.schemas import Brief, SegmentDraft


class CheckResult(BaseModel):
    name: str
    passed: bool
    detail: str


def run_checks(brief: Brief, segments: list[SegmentDraft]) -> list[CheckResult]:
    results = []

    # 1. Coverage: every agenda item has exactly one segment.
    seg_items = [s.agenda_item for s in segments if s.kind == SegmentKind.AGENDA_ITEM]
    missing = [a for a in brief.agenda if a not in seg_items]
    extra = [i for i in seg_items if i not in brief.agenda]
    results.append(CheckResult(
        name="coverage", passed=not missing and not extra,
        detail=f"missing={missing} extra={extra}" if missing or extra
               else f"all {len(brief.agenda)} agenda items covered",
    ))

    # 2. Structure: opening and closing exist.
    kinds = [s.kind for s in segments]
    results.append(CheckResult(
        name="structure",
        passed=kinds.count(SegmentKind.OPENING) == 1 and kinds.count(SegmentKind.CLOSING) == 1,
        detail=f"kinds={kinds}",
    ))

    # 3. Timing: segment minutes sum to duration within tolerance.
    total = sum(s.time_minutes for s in segments)
    tol = brief.duration_minutes * settings.timing_tolerance
    results.append(CheckResult(
        name="timing", passed=abs(total - brief.duration_minutes) <= tol,
        detail=f"{total} min vs brief {brief.duration_minutes} (±{tol:.0f})",
    ))

    # 4. Content/code ratio within tolerance (measured on block minutes).
    code_min = sum(b.est_minutes for s in segments for b in s.blocks
                   if b.type == BlockType.CODE_WALKTHROUGH)
    teach_min = sum(b.est_minutes for s in segments for b in s.blocks
                    if b.type in (BlockType.NARRATION, BlockType.CODE_WALKTHROUGH))
    actual_pct = 100 * code_min / teach_min if teach_min else 0
    want_pct = brief.content_code_ratio["code"]
    results.append(CheckResult(
        name="code_ratio",
        passed=abs(actual_pct - want_pct) <= settings.ratio_tolerance_pp,
        detail=f"{actual_pct:.0f}% code vs brief {want_pct}% (±{settings.ratio_tolerance_pp}pp)",
    ))

    # 5. Checkpoint cadence: at least one per N minutes.
    n_checkpoints = sum(1 for s in segments for b in s.blocks if b.type == BlockType.CHECKPOINT)
    needed = brief.duration_minutes // settings.checkpoint_every_minutes
    results.append(CheckResult(
        name="checkpoints", passed=n_checkpoints >= max(1, needed),
        detail=f"{n_checkpoints} checkpoints, need >= {max(1, needed)}",
    ))

    # 6. Transitions present between segments (all but closing end with one).
    lacking = [
        s.agenda_item or s.kind for s in segments[:-1]
        if not any(b.type == BlockType.TRANSITION for b in s.blocks)
    ]
    results.append(CheckResult(
        name="transitions", passed=not lacking,
        detail=f"segments missing transitions: {lacking}" if lacking else "all present",
    ))

    # 7. No re-teaching: covered topics must not appear as segment subjects or
    #    as taught-from-scratch headings.
    reteach = [
        t for t in brief.topics_covered
        if any(t.lower() in (s.agenda_item or "").lower() for s in segments)
    ]
    results.append(CheckResult(
        name="no_reteaching", passed=not reteach,
        detail=f"covered topics taught as segments: {reteach}" if reteach else "clean",
    ))

    return results


def all_passed(results: list[CheckResult]) -> bool:
    return all(r.passed for r in results)
