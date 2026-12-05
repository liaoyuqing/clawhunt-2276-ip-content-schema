"""Schema validation is wired into the write path, not only into the tests."""
from __future__ import annotations

import pytest

from app.content_schemas import ContentSchemaError
from app.models.enums import OutputType, VersionSource
from app.services.ip_content import add_version, create_output


def test_invalid_payload_never_reaches_the_database(
    session, org_id, project_id
) -> None:
    """A chapters payload without the chapters array is refused before INSERT."""
    output = create_output(
        session, org_id=org_id, project_id=project_id, output_type=OutputType.CHAPTERS
    )
    with pytest.raises(ContentSchemaError) as excinfo:
        add_version(
            session,
            output,
            content={"schema_version": "1.0"},
            source=VersionSource.AI,
        )
    assert excinfo.value.output_type == "chapters"


def test_rows_are_not_written_when_validation_fails(session, org_id, project_id) -> None:
    from sqlalchemy import func, select

    from app.models.ip_output import IPOutputVersion

    output = create_output(
        session, org_id=org_id, project_id=project_id, output_type=OutputType.CLIP_SCRIPT
    )
    with pytest.raises(ContentSchemaError):
        add_version(session, output, content={"schema_version": "1.0"}, source=VersionSource.AI)
    count = session.execute(
        select(func.count()).select_from(IPOutputVersion).where(
            IPOutputVersion.output_id == output.id
        )
    ).scalar_one()
    assert count == 0
    assert output.current_version_id is None


def test_show_notes_payload_is_accepted(session, org_id, project_id) -> None:
    output = create_output(
        session, org_id=org_id, project_id=project_id, output_type=OutputType.SHOW_NOTES
    )
    version = add_version(
        session,
        output,
        content={"schema_version": "1.0", "headline": "标题", "summary": "摘要。"},
        source=VersionSource.HUMAN,
    )
    assert version.version_no == 1
    assert version.content["headline"] == "标题"
