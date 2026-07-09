"""Pydantic schemas — the domain model.

These are the shapes the API speaks, the pipeline passes between stages, and the
LLM's structured output must conform to. The DB stores them per models.py.
"""

from uuid import UUID

from pydantic import BaseModel, Field, field_validator, model_validator

from .enums import BlockType, RegenScope, SegmentKind, VerificationStatus


# ---------- Brief (the input contract) ----------

class Brief(BaseModel):
    topic: str = Field(min_length=3)
    agenda: list[str] = Field(min_length=1)
    audience_split: dict[str, int]  # keys: beginner, advanced
    duration_minutes: int
    content_code_ratio: dict[str, int]  # keys: content, code
    topics_covered: list[str] = []

    @field_validator("audience_split", "content_code_ratio")
    @classmethod
    def sums_to_100(cls, v: dict) -> dict:
        if sum(v.values()) != 100:
            raise ValueError(f"values must sum to 100, got {sum(v.values())}")
        return v

    @model_validator(mode="after")
    def agenda_not_already_covered(self):
        overlap = {a.lower() for a in self.agenda} & {t.lower() for t in self.topics_covered}
        if overlap:
            raise ValueError(f"agenda items also listed as already covered: {overlap}")
        return self


class Warning_(BaseModel):
    code: str
    message: str
    suggestions: list[str]


# ---------- Script content ----------

class Verification(BaseModel):
    status: VerificationStatus
    notes: str = ""


class Block(BaseModel):
    type: BlockType
    content: str
    est_minutes: float
    # checkpoint blocks: MCQ options, correct one prefixed "[x] " (cue-card style)
    choices: list[str] | None = None
    # code blocks: outcome of the gate's VERIFY step
    verification: Verification | None = None


class SegmentDraft(BaseModel):
    """What the generator produces for one segment (before it has DB identity)."""
    kind: SegmentKind
    agenda_item: str | None = None
    time_minutes: int
    rationale: str
    blocks: list[Block]

    @model_validator(mode="after")
    def agenda_item_only_on_agenda_segments(self):
        # Models like to fill agenda_item="opening" on the opening; the DB
        # constraint (and the domain) say it belongs to agenda_item kind only.
        if self.kind != SegmentKind.AGENDA_ITEM:
            self.agenda_item = None
        return self


class Candidate(BaseModel):
    """A losing best-of-N draft, kept so the reviewer can swap it in."""
    blocks: list[Block]
    rationale: str
    score: float
    score_detail: dict


# ---------- Session plan (Stage 1 output) ----------

class PlannedSegment(BaseModel):
    kind: SegmentKind
    agenda_item: str | None = None
    time_minutes: int
    # Live-code budget in minutes (0 = no code blocks). A number, not a bool:
    # the brief's global code ratio only lands when the plan allocates it
    # numerically and each segment is held to its local quota.
    code_minutes: int = 0
    checkpoint_count: int
    goal: str                    # one line: what this segment must land
    callbacks: list[str] = []    # topics_covered items to reference, not re-teach

    @property
    def carries_code(self) -> bool:
        return self.code_minutes > 0

    @model_validator(mode="after")
    def agenda_item_only_on_agenda_segments(self):
        if self.kind != SegmentKind.AGENDA_ITEM:
            self.agenda_item = None
        return self


class SessionPlan(BaseModel):
    narrative_arc: str           # how the session builds, start to finish
    segments: list[PlannedSegment]


# ---------- API responses ----------

class SegmentOut(BaseModel):
    id: UUID
    position: int
    kind: str
    agenda_item: str | None
    time_minutes: int
    rationale: str
    status: str
    blocks: list[Block]
    candidates: list[Candidate]
    annotations: list[dict]

    model_config = {"from_attributes": True}


class ScriptOut(BaseModel):
    id: UUID
    brief_id: UUID
    version: int
    status: str
    quality_report: dict | None
    segments: list[SegmentOut]

    model_config = {"from_attributes": True}


class BriefOut(Brief):
    id: UUID
    warnings: list[Warning_]

    model_config = {"from_attributes": True}


class RegenerateRequest(BaseModel):
    feedback: str = ""
    scope: RegenScope = RegenScope.SEGMENT


class SegmentEditRequest(BaseModel):
    blocks: list[Block]
    time_minutes: int | None = None
