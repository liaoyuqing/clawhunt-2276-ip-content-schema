"""``ip_outputs`` and ``ip_output_versions``.

An *output* is the editorial slot ("the chapter list of project X"); a *version*
is one immutable draft of its content. The slot points at the version currently
under review so readers do not have to sort by ``version_no`` on every fetch.
"""
from __future__ import annotations

import enum
import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Enum as SAEnum,
    ForeignKey,
    Integer,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import AuditMixin, Base, OrgScopeMixin, UUIDPrimaryKeyMixin
from app.models.enums import OutputType, ReviewStatus, VersionSource


def enum_column(py_enum: type[enum.Enum], type_name: str) -> SAEnum:
    """Native PG enum that stores the lower-case *value* of each member.

    SQLAlchemy defaults to the member *name* (``SHOW_NOTES``); the platform
    contract and the JSON Schemas use the value (``show_notes``), so the two
    layers would disagree on every row without this callable.
    """
    return SAEnum(
        py_enum,
        name=type_name,
        values_callable=lambda e: [m.value for m in e],
        native_enum=True,
    )


DRAFT_DEFAULT = "draft"


class IPOutput(UUIDPrimaryKeyMixin, OrgScopeMixin, AuditMixin, Base):
    """One editable IP artefact slot inside a project."""

    __tablename__ = "ip_outputs"

    project_id: Mapped[uuid.UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False, index=True)
    output_type: Mapped[OutputType] = mapped_column(enum_column(OutputType, "output_type"), nullable=False)

    # Populated by the service layer once the first version exists; a freshly
    # created slot legitimately has no content yet.
    current_version_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey(
            "ip_output_versions.id",
            name="fk_ip_outputs_current_version_id_ip_output_versions",
            use_alter=True,
            ondelete="SET NULL",
        ),
        nullable=True,
    )

    review_status: Mapped[ReviewStatus] = mapped_column(
        enum_column(ReviewStatus, "review_status"),
        nullable=False,
        server_default=text("'draft'"),
    )
    # Row id in the review queue owned by another work order; null until queued.
    review_item_id: Mapped[uuid.UUID | None] = mapped_column(PGUUID(as_uuid=True), nullable=True)

    # Flipped to true when the transcript a version was derived from changes.
    is_stale: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("false")
    )
    guest_confirmed: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("false")
    )
    guest_confirmed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    versions: Mapped[list["IPOutputVersion"]] = relationship(
        back_populates="output",
        foreign_keys="IPOutputVersion.output_id",
        cascade="all, delete-orphan",
        order_by="IPOutputVersion.version_no",
    )

    __table_args__ = (
        CheckConstraint(
            "guest_confirmed_at IS NULL OR guest_confirmed",
            name="guest_confirmed_at_requires_flag",
        ),
    )

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return f"<IPOutput {self.id} {self.output_type} v={self.current_version_id}>"


class IPOutputVersion(UUIDPrimaryKeyMixin, OrgScopeMixin, AuditMixin, Base):
    """One immutable snapshot of the content of an output."""

    __tablename__ = "ip_output_versions"

    output_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey(
            "ip_outputs.id",
            name="fk_ip_output_versions_output_id_ip_outputs",
            ondelete="CASCADE",
        ),
        nullable=False,
        index=True,
    )
    # Monotonic per output, starting at 1.
    version_no: Mapped[int] = mapped_column(Integer, nullable=False)

    # Shape is fixed by ``schemas/{output_type}.schema.json``; see README.
    content: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)

    source: Mapped[VersionSource] = mapped_column(
        enum_column(VersionSource, "version_source"), nullable=False
    )
    prompt_version: Mapped[str | None] = mapped_column(String(64), nullable=True)
    model_name: Mapped[str | None] = mapped_column(String(128), nullable=True)

    output: Mapped[IPOutput] = relationship(
        back_populates="versions", foreign_keys=[output_id]
    )

    __table_args__ = (
        UniqueConstraint(
            "output_id",
            "version_no",
            name="uq_ip_output_versions_output_id_version_no",
        ),
        CheckConstraint("version_no >= 1", name="version_no_positive"),
    )

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return f"<IPOutputVersion {self.output_id} #{self.version_no}>"
