"""Stage 1a — code-level feasibility checks. No LLM involved.

Hard errors are raised by the Brief schema itself (schemas.py). This module
produces *warnings*: the brief is possible but internally strained, and the
instructor decides — trim, extend, or proceed anyway.
"""

from backend.app.config import settings
from backend.app.schemas import Brief, Warning_


def feasibility_warnings(brief: Brief) -> list[Warning_]:
    warnings: list[Warning_] = []

    if not settings.min_duration <= brief.duration_minutes <= settings.max_duration:
        warnings.append(Warning_(
            code="DURATION_OUT_OF_RANGE",
            message=(
                f"{brief.duration_minutes} min is outside the usual class range "
                f"({settings.min_duration}–{settings.max_duration} min)."
            ),
            suggestions=["adjust duration", "proceed anyway"],
        ))

    # Time actually available for teaching agenda items.
    checkpoints = brief.duration_minutes // settings.checkpoint_every_minutes
    overhead = (
        settings.opening_minutes
        + settings.closing_minutes
        + checkpoints * settings.checkpoint_minutes
    )
    teachable = brief.duration_minutes - overhead
    per_item = teachable / len(brief.agenda)

    if per_item < settings.min_minutes_per_item:
        warnings.append(Warning_(
            code="AGENDA_TOO_DENSE",
            message=(
                f"{len(brief.agenda)} agenda items in {brief.duration_minutes} min leaves "
                f"~{per_item:.0f} min per item after opening, closing and checkpoints — "
                f"enough to mention each topic, not to teach it "
                f"(floor: {settings.min_minutes_per_item} min)."
            ),
            suggestions=["trim the agenda", "extend the duration", "proceed anyway"],
        ))
    elif per_item > settings.max_minutes_per_item:
        warnings.append(Warning_(
            code="AGENDA_TOO_SPARSE",
            message=(
                f"~{per_item:.0f} min per agenda item is a lot of time per topic — "
                f"consider splitting items into sub-topics."
            ),
            suggestions=["split agenda items", "shorten the duration", "proceed anyway"],
        ))

    code_pct = brief.content_code_ratio.get("code", 0)
    code_shaped = any(
        any(w in item.lower() for w in ("code", "coding", "hands-on", "implement",
                                        "query", "queries", "demo", "build", "write"))
        for item in brief.agenda
    )
    if code_pct >= 40 and not code_shaped:
        warnings.append(Warning_(
            code="CODE_RATIO_VS_AGENDA",
            message=(
                f"The brief asks for {code_pct}% code, but no agenda item looks "
                f"hands-on. The plan will attach live-coding to conceptual items."
            ),
            suggestions=["add a hands-on agenda item", "lower the code ratio", "proceed anyway"],
        ))

    return warnings
