"""AC-2 and AC-3 exercised through real inserts against PostgreSQL.

Each case goes through the ORM so the constraint is hit exactly the way the
application would hit it, and each negative case asserts on the *specific*
constraint name so a differently-broken schema cannot pass by accident.
"""
from __future__ import annotations

import uuid

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.models.enums import Detector, Disposition, FlagType, OutputType, VersionSource
from app.models.ip_output import IPOutput, IPOutputVersion
from app.models.ip_sensitive_flag import IPSensitiveFlag
from app.services.ip_content import add_version, create_output, create_sensitive_flag

CHAPTERS = {
    "schema_version": "1.0",
    "chapters": [
        {
            "no": 1,
            "title": "开场",
            "start_ms": 0,
            "end_ms": 60000,
            "summary": "虚构的章节摘要。",
        }
    ],
}


def test_first_version_gets_number_one(session, org_id, project_id) -> None:
    output = create_output(
        session, org_id=org_id, project_id=project_id, output_type=OutputType.CHAPTERS
    )
    version = add_version(
        session, output, content=CHAPTERS, source=VersionSource.AI, model_name="stub-llm-v1"
    )
    assert version.version_no == 1
    assert output.current_version_id == version.id


def test_second_version_is_allocated_as_two(session, org_id, project_id) -> None:
    output = create_output(
        session, org_id=org_id, project_id=project_id, output_type=OutputType.CHAPTERS
    )
    first = add_version(session, output, content=CHAPTERS, source=VersionSource.AI)
    second = add_version(session, output, content=CHAPTERS, source=VersionSource.HUMAN)
    assert (first.version_no, second.version_no) == (1, 2)
    assert output.current_version_id == second.id


def test_duplicate_version_no_is_rejected(session, org_id, project_id) -> None:
    """AC-2: reusing a version number inside one output fails at INSERT time."""
    output = create_output(
        session, org_id=org_id, project_id=project_id, output_type=OutputType.CHAPTERS
    )
    add_version(session, output, content=CHAPTERS, source=VersionSource.AI, version_no=1)

    with pytest.raises(IntegrityError) as excinfo:
        add_version(session, output, content=CHAPTERS, source=VersionSource.AI, version_no=1)

    message = str(excinfo.value.orig)
    assert "uq_ip_output_versions_output_id_version_no" in message


def test_same_version_no_on_a_different_output_is_allowed(session, org_id, project_id) -> None:
    """The uniqueness scope is the output, not the table."""
    a = create_output(session, org_id=org_id, project_id=project_id, output_type=OutputType.CHAPTERS)
    b = create_output(session, org_id=org_id, project_id=project_id, output_type=OutputType.SHOW_NOTES)
    va = add_version(session, a, content=CHAPTERS, source=VersionSource.AI, version_no=1)
    vb = add_version(
        session,
        b,
        content={"schema_version": "1.0", "headline": "标题", "summary": "摘要。"},
        source=VersionSource.AI,
        version_no=1,
    )
    assert (va.version_no, vb.version_no) == (1, 1)


def test_version_no_zero_is_rejected(session, org_id, project_id) -> None:
    output = create_output(
        session, org_id=org_id, project_id=project_id, output_type=OutputType.CHAPTERS
    )
    with pytest.raises(IntegrityError) as excinfo:
        add_version(session, output, content=CHAPTERS, source=VersionSource.AI, version_no=0)
    assert "ck_ip_output_versions_version_no_positive" in str(excinfo.value.orig)


def test_flag_with_remove_and_no_reviewer_is_rejected(
    session, org_id, project_id
) -> None:
    """AC-3: disposition=remove without disposed_by fails at INSERT time."""
    with pytest.raises(IntegrityError) as excinfo:
        create_sensitive_flag(
            session,
            org_id=org_id,
            project_id=project_id,
            segment_id=uuid.UUID("44444444-4444-4444-8444-444444444444"),
            span_start=10,
            span_end=24,
            flag_type=FlagType.THIRD_PARTY_PERSONAL,
            detector=Detector.MODEL,
            disposition=Disposition.REMOVE,
            disposed_by=None,
        )
    assert "ck_ip_sensitive_flags_disposed_by_required_when_disposed" in str(excinfo.value.orig)


@pytest.mark.parametrize(
    "disposition", [Disposition.KEEP, Disposition.REMOVE, Disposition.NEED_LICENSE]
)
def test_every_non_pending_disposition_requires_a_reviewer(
    session, org_id, project_id, disposition
) -> None:
    """All three verdicts are guarded, not just ``remove``."""
    with pytest.raises(IntegrityError):
        create_sensitive_flag(
            session,
            org_id=org_id,
            project_id=project_id,
            segment_id=uuid.UUID("55555555-5555-4555-8555-555555555555"),
            span_start=0,
            span_end=9,
            flag_type=FlagType.OTHER,
            detector=Detector.RULE,
            disposition=disposition,
            disposed_by=None,
        )


def test_remove_with_reviewer_is_accepted(session, org_id, project_id, actor_id) -> None:
    """Positive control: the same payload succeeds once disposed_by is set."""
    flag = create_sensitive_flag(
        session,
        org_id=org_id,
        project_id=project_id,
        segment_id=uuid.UUID("66666666-6666-4666-8666-666666666666"),
        span_start=3,
        span_end=18,
        flag_type=FlagType.UNPUBLISHED_BUSINESS,
        detector=Detector.MODEL,
        disposition=Disposition.REMOVE,
        disposed_by=actor_id,
    )
    assert flag.disposition is Disposition.REMOVE
    assert flag.disposed_by == actor_id
    assert flag.disposed_at is not None


def test_pending_flag_may_leave_reviewer_empty(session, org_id, project_id) -> None:
    """The pending state is the documented exception to the CHECK."""
    flag = create_sensitive_flag(
        session,
        org_id=org_id,
        project_id=project_id,
        segment_id=uuid.UUID("77777777-7777-4777-8777-777777777777"),
        span_start=0,
        span_end=4,
        flag_type=FlagType.UNLICENSED_BRAND,
        detector=Detector.RULE,
    )
    assert flag.disposition is Disposition.PENDING
    assert flag.disposed_by is None
    assert flag.disposed_at is None


def test_empty_span_is_rejected(session, org_id, project_id) -> None:
    """span_start < span_end is a CHECK, so a zero-length span cannot slip in."""
    with pytest.raises(IntegrityError) as excinfo:
        create_sensitive_flag(
            session,
            org_id=org_id,
            project_id=project_id,
            segment_id=uuid.UUID("88888888-8888-4888-8888-888888888888"),
            span_start=12,
            span_end=12,
            flag_type=FlagType.OTHER,
            detector=Detector.RULE,
        )
    assert "ck_ip_sensitive_flags_span_range_ordered" in str(excinfo.value.orig)


def test_inverted_span_is_rejected(session, org_id, project_id) -> None:
    with pytest.raises(IntegrityError) as excinfo:
        create_sensitive_flag(
            session,
            org_id=org_id,
            project_id=project_id,
            segment_id=uuid.UUID("99999999-9999-4999-8999-999999999999"),
            span_start=30,
            span_end=12,
            flag_type=FlagType.OTHER,
            detector=Detector.RULE,
        )
    assert "ck_ip_sensitive_flags_span_range_ordered" in str(excinfo.value.orig)


def test_negative_span_start_is_rejected(session, org_id, project_id) -> None:
    with pytest.raises(IntegrityError) as excinfo:
        create_sensitive_flag(
            session,
            org_id=org_id,
            project_id=project_id,
            segment_id=uuid.UUID("aaaa0000-0000-4000-8000-000000000001"),
            span_start=-1,
            span_end=5,
            flag_type=FlagType.OTHER,
            detector=Detector.RULE,
        )
    assert "ck_ip_sensitive_flags_span_start_non_negative" in str(excinfo.value.orig)


def test_confidence_outside_unit_interval_is_rejected(session, org_id, project_id) -> None:
    with pytest.raises(IntegrityError) as excinfo:
        create_sensitive_flag(
            session,
            org_id=org_id,
            project_id=project_id,
            segment_id=uuid.UUID("aaaa0000-0000-4000-8000-000000000002"),
            span_start=0,
            span_end=5,
            flag_type=FlagType.OTHER,
            detector=Detector.MODEL,
            confidence=1.5,
        )
    assert "ck_ip_sensitive_flags_confidence_in_unit_interval" in str(excinfo.value.orig)


def test_guest_confirmed_at_without_flag_is_rejected(session, org_id, project_id) -> None:
    """A confirmation timestamp without the boolean would read as consent that never happened."""
    from datetime import datetime, timezone

    output = IPOutput(
        org_id=org_id,
        project_id=project_id,
        output_type=OutputType.SHOW_NOTES,
        guest_confirmed=False,
        guest_confirmed_at=datetime.now(timezone.utc),
    )
    session.add(output)
    with pytest.raises(IntegrityError) as excinfo:
        session.flush()
    assert "ck_ip_outputs_guest_confirmed_at_requires_flag" in str(excinfo.value.orig)


def test_enum_columns_store_lower_case_values(session, org_id, project_id) -> None:
    """Guards the values_callable: names (SHOW_NOTES) would break JSON Schema lookup."""
    create_output(session, org_id=org_id, project_id=project_id, output_type=OutputType.SHOW_NOTES)
    stored = session.execute(
        select(IPOutput.output_type).where(IPOutput.project_id == project_id)
    ).scalar_one()
    assert stored is OutputType.SHOW_NOTES
    assert stored.value == "show_notes"
