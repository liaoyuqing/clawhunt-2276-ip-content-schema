"""Write paths for outputs, versions and sensitive flags.

The database enforces the hard invariants (unique version numbers, the
reviewer CHECK, the span ordering). These helpers add the parts a constraint
cannot express - schema validation before a payload is stored, and the
``current_version_id`` / ``disposed_at`` side effects that must move together
with the row - so callers never have to remember the order of operations.
"""
from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any, Mapping

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.content_schemas import validate_content
from app.models.enums import Disposition
from app.models.ip_output import IPOutput, IPOutputVersion
from app.models.ip_sensitive_flag import IPSensitiveFlag


def _now() -> datetime:
    return datetime.now(timezone.utc)


def create_output(
    session: Session,
    *,
    org_id: uuid.UUID,
    project_id: uuid.UUID,
    output_type: Any,
    site_id: uuid.UUID | None = None,
    created_by: uuid.UUID | None = None,
) -> IPOutput:
    """Create an empty output slot and flush it so callers get an id."""
    output = IPOutput(
        org_id=org_id,
        site_id=site_id,
        project_id=project_id,
        output_type=output_type,
        created_by=created_by,
    )
    session.add(output)
    session.flush()
    return output


def next_version_no(session: Session, output_id: uuid.UUID) -> int:
    """Next free version number for one output (1 for the first)."""
    highest = session.execute(
        select(func.max(IPOutputVersion.version_no)).where(
            IPOutputVersion.output_id == output_id
        )
    ).scalar_one_or_none()
    return 1 if highest is None else highest + 1


def add_version(
    session: Session,
    output: IPOutput,
    *,
    content: Mapping[str, Any],
    source: Any,
    prompt_version: str | None = None,
    model_name: str | None = None,
    created_by: uuid.UUID | None = None,
    version_no: int | None = None,
    make_current: bool = True,
) -> IPOutputVersion:
    """Append a version, validating ``content`` against the type schema first.

    ``version_no`` is allocated as ``max(version_no) + 1`` for the output unless
    the caller passes an explicit one. Two concurrent allocations can pick the
    same number; the unique constraint on ``(output_id, version_no)`` rejects the
    loser, which the caller is expected to retry with a fresh allocation.
    """
    validate_content(output.output_type, content)

    if version_no is None:
        version_no = next_version_no(session, output.id)

    version = IPOutputVersion(
        org_id=output.org_id,
        site_id=output.site_id,
        output_id=output.id,
        version_no=version_no,
        content=dict(content),
        source=source,
        prompt_version=prompt_version,
        model_name=model_name,
        created_by=created_by,
    )
    session.add(version)
    session.flush()

    if make_current:
        output.current_version_id = version.id
        session.flush()
    return version


def create_sensitive_flag(
    session: Session,
    *,
    org_id: uuid.UUID,
    project_id: uuid.UUID,
    segment_id: uuid.UUID,
    span_start: int,
    span_end: int,
    flag_type: Any,
    detector: Any,
    reason: str | None = None,
    confidence: float = 1.0,
    disposition: Any = Disposition.PENDING,
    disposed_by: uuid.UUID | None = None,
    note: str | None = None,
    site_id: uuid.UUID | None = None,
    created_by: uuid.UUID | None = None,
) -> IPSensitiveFlag:
    """Record one flag; the reviewer CHECK fires on flush if the verdict is bare."""
    flag = IPSensitiveFlag(
        org_id=org_id,
        site_id=site_id,
        project_id=project_id,
        segment_id=segment_id,
        span_start=span_start,
        span_end=span_end,
        flag_type=flag_type,
        detector=detector,
        reason=reason,
        confidence=confidence,
        disposition=disposition,
        disposed_by=disposed_by,
        disposed_at=_now() if disposition is not Disposition.PENDING else None,
        note=note,
        created_by=created_by,
    )
    session.add(flag)
    session.flush()
    return flag


def dispose_flag(
    session: Session,
    flag: IPSensitiveFlag,
    *,
    disposition: Disposition,
    disposed_by: uuid.UUID,
    note: str | None = None,
) -> IPSensitiveFlag:
    """Apply a reviewer verdict; ``disposed_by`` is required on purpose."""
    if disposition is Disposition.PENDING:
        raise ValueError("cannot move a flag back to pending; record a new flag instead")
    flag.disposition = disposition
    flag.disposed_by = disposed_by
    flag.disposed_at = _now()
    if note is not None:
        flag.note = note
    session.flush()
    return flag


def mark_project_outputs_stale(session: Session, project_id: uuid.UUID) -> int:
    """Mark every output of a project stale after its transcript changed.

    Called by the transcription work order when a segment text is edited: the
    chapter list and the show notes derived from that transcript no longer match.
    """
    outputs = (
        session.execute(select(IPOutput).where(IPOutput.project_id == project_id))
        .scalars()
        .all()
    )
    for output in outputs:
        output.is_stale = True
    session.flush()
    return len(outputs)
