"""``ip_sensitive_flags``: character offsets that must be reviewed before publishing.

A flag never copies the sensitive text. It stores where the span starts and ends
inside one transcript segment, so removing or correcting the source transcript
cannot leave a stale copy of somebody else's unpublished data in this table.
"""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    text,
)
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db import AuditMixin, Base, OrgScopeMixin, UUIDPrimaryKeyMixin
from app.models.enums import Detector, Disposition, FlagType
from app.models.ip_output import enum_column


class IPSensitiveFlag(UUIDPrimaryKeyMixin, OrgScopeMixin, AuditMixin, Base):
    """One detected sensitive span awaiting a reviewer disposition."""

    __tablename__ = "ip_sensitive_flags"

    project_id: Mapped[uuid.UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False, index=True)
    # Transcript segment owned by the transcription work order; no local FK yet.
    segment_id: Mapped[uuid.UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False, index=True)

    # Character offsets inside the segment text. Both ends are half-open:
    # [span_start, span_end), so an empty span is rejected by the CHECK below.
    span_start: Mapped[int] = mapped_column(Integer, nullable=False)
    span_end: Mapped[int] = mapped_column(Integer, nullable=False)

    flag_type: Mapped[FlagType] = mapped_column(enum_column(FlagType, "flag_type"), nullable=False)
    detector: Mapped[Detector] = mapped_column(enum_column(Detector, "detector"), nullable=False)

    # Reviewer-facing explanation. Nullable: a rule hit carries only the rule id.
    reason: Mapped[str | None] = mapped_column(String(512), nullable=True)
    # Detector confidence in [0, 1]; rule hits write 1.0.
    confidence: Mapped[float] = mapped_column(Float, nullable=False, server_default=text("1.0"))

    disposition: Mapped[Disposition] = mapped_column(
        enum_column(Disposition, "disposition"),
        nullable=False,
        server_default=text("'pending'"),
    )
    disposed_by: Mapped[uuid.UUID | None] = mapped_column(PGUUID(as_uuid=True), nullable=True)
    disposed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    note: Mapped[str | None] = mapped_column(String(1024), nullable=True)

    __table_args__ = (
        # AC-3 lives here: any verdict other than pending must name its reviewer.
        CheckConstraint(
            "disposition = 'pending' OR disposed_by IS NOT NULL",
            name="disposed_by_required_when_disposed",
        ),
        CheckConstraint("span_start >= 0", name="span_start_non_negative"),
        CheckConstraint("span_start < span_end", name="span_range_ordered"),
        CheckConstraint(
            "confidence >= 0.0 AND confidence <= 1.0",
            name="confidence_in_unit_interval",
        ),
    )

    @property
    def span_length(self) -> int:
        """Number of characters covered by the flag."""
        return self.span_end - self.span_start

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return (
            f"<IPSensitiveFlag {self.flag_type} [{self.span_start},{self.span_end}) "
            f"{self.disposition}>"
        )
