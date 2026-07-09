"""SQLAlchemy models — the storage schema.

Row-vs-JSONB rule: a thing gets its own table iff the system addresses, mutates,
or queries it independently. Segments are rows (per-segment approval/regen);
blocks are JSONB inside their segment (always read/replaced as a unit).
"""

import uuid

from sqlalchemy import (
    Boolean, CheckConstraint, DateTime, ForeignKey, Integer, Text,
    UniqueConstraint, func,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base


def _uuid() -> uuid.UUID:
    return uuid.uuid4()


class Brief(Base):
    __tablename__ = "briefs"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    topic: Mapped[str] = mapped_column(Text)
    agenda: Mapped[list] = mapped_column(JSONB)                 # ordered list[str]
    audience_split: Mapped[dict] = mapped_column(JSONB)         # {"beginner": 70, "advanced": 30}
    duration_minutes: Mapped[int] = mapped_column(Integer)
    content_code_ratio: Mapped[dict] = mapped_column(JSONB)     # {"content": 60, "code": 40}
    topics_covered: Mapped[list] = mapped_column(JSONB, default=list)
    warnings: Mapped[list] = mapped_column(JSONB, default=list)
    proceeded_despite_warnings: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[str] = mapped_column(DateTime(timezone=True), server_default=func.now())

    scripts = relationship("Script", back_populates="brief", cascade="all, delete-orphan")


class Script(Base):
    __tablename__ = "scripts"
    __table_args__ = (
        UniqueConstraint("brief_id", "version", name="one_version_per_brief"),
        CheckConstraint("status IN ('draft', 'in_review', 'approved')", name="valid_status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    brief_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("briefs.id", ondelete="CASCADE"))
    version: Mapped[int] = mapped_column(Integer, default=1)
    status: Mapped[str] = mapped_column(Text, default="draft")
    session_plan: Mapped[dict] = mapped_column(JSONB)           # Stage-1 plan; needed for regens
    quality_report: Mapped[dict | None] = mapped_column(JSONB, nullable=True)  # Stage-3 ledger
    created_at: Mapped[str] = mapped_column(DateTime(timezone=True), server_default=func.now())
    approved_at: Mapped[str | None] = mapped_column(DateTime(timezone=True), nullable=True)

    brief = relationship("Brief", back_populates="scripts")
    segments = relationship(
        "Segment", back_populates="script",
        cascade="all, delete-orphan", order_by="Segment.position",
    )


class Segment(Base):
    __tablename__ = "segments"
    __table_args__ = (
        UniqueConstraint("script_id", "position", name="one_position_per_script"),
        CheckConstraint("kind IN ('opening', 'agenda_item', 'closing')", name="valid_kind"),
        CheckConstraint(
            "status IN ('generated', 'edited', 'approved', 'regen_requested')",
            name="valid_segment_status",
        ),
        CheckConstraint(
            "(kind = 'agenda_item') = (agenda_item IS NOT NULL)",
            name="agenda_item_iff_kind",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    script_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("scripts.id", ondelete="CASCADE"))
    position: Mapped[int] = mapped_column(Integer)
    kind: Mapped[str] = mapped_column(Text)
    agenda_item: Mapped[str | None] = mapped_column(Text, nullable=True)
    time_minutes: Mapped[int] = mapped_column(Integer)
    rationale: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(Text, default="generated")
    blocks: Mapped[list] = mapped_column(JSONB)                 # list[Block] — see schemas.py
    candidates: Mapped[list] = mapped_column(JSONB, default=list)  # losing best-of-N drafts + scores
    annotations: Mapped[list] = mapped_column(JSONB, default=list)  # gate items escalated to reviewer
    updated_at: Mapped[str] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    script = relationship("Script", back_populates="segments")


class Edit(Base):
    """Append-only log of every instructor intervention — the signal the
    assignment calls 'the most valuable the system produces'."""

    __tablename__ = "edits"
    __table_args__ = (
        CheckConstraint("action IN ('regenerate', 'manual_edit')", name="valid_action"),
        CheckConstraint("scope IN ('segment', 'all_unapproved')", name="valid_scope"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    script_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("scripts.id", ondelete="CASCADE"))
    segment_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("segments.id", ondelete="CASCADE"))
    action: Mapped[str] = mapped_column(Text)
    scope: Mapped[str] = mapped_column(Text, default="segment")
    feedback_text: Mapped[str | None] = mapped_column(Text, nullable=True)  # null for manual edits
    before: Mapped[dict] = mapped_column(JSONB)
    after: Mapped[dict] = mapped_column(JSONB)
    created_at: Mapped[str] = mapped_column(DateTime(timezone=True), server_default=func.now())
