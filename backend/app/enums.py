"""All domain vocabularies in one place. Every status/kind/type string in the
system comes from here — schemas, pipeline logic, and API responses share one
definition, so a typo is an ImportError instead of a silent bug.

(SQLAlchemy CHECK constraints in models.py mirror these values.)
"""

from enum import StrEnum


class ScriptStatus(StrEnum):
    DRAFT = "draft"
    IN_REVIEW = "in_review"
    APPROVED = "approved"


class SegmentKind(StrEnum):
    OPENING = "opening"
    AGENDA_ITEM = "agenda_item"
    CLOSING = "closing"


class SegmentStatus(StrEnum):
    GENERATED = "generated"
    EDITED = "edited"
    APPROVED = "approved"
    REGEN_REQUESTED = "regen_requested"


class BlockType(StrEnum):
    NARRATION = "narration"
    CODE_WALKTHROUGH = "code_walkthrough"
    CHECKPOINT = "checkpoint"
    TRANSITION = "transition"


class VerificationStatus(StrEnum):
    PASSED = "passed"
    FIXED = "fixed"
    FLAGGED = "flagged"


class EditAction(StrEnum):
    REGENERATE = "regenerate"
    MANUAL_EDIT = "manual_edit"


class RegenScope(StrEnum):
    SEGMENT = "segment"
    ALL_UNAPPROVED = "all_unapproved"


class Severity(StrEnum):
    MAJOR = "major"
    MINOR = "minor"


class GateActionType(StrEnum):
    REVISED = "revised"
    KEPT_INCUMBENT = "kept_incumbent"
    ESCALATED = "escalated"
    ANNOTATED = "annotated"


class GateVerdict(StrEnum):
    CLEAN = "clean"
    REVISED = "revised"
    NEEDS_ATTENTION = "needs_attention"
