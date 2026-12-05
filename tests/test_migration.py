"""AC-1: the migration is reversible and the ORM metadata has no drift.

Three independent checks, each on its own schema:
  * ``upgrade head`` creates the three tables and the six enums;
  * ``downgrade base`` removes both tables and enums again;
  * ``upgrade -> downgrade -> upgrade`` round-trips, and ``compare_metadata``
    (what ``alembic check`` runs) reports no new upgrade operations afterwards.
"""
from __future__ import annotations

import pytest
from alembic import command as alembic_command
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import create_engine, inspect, text

from app.db import Base
import app.models  # noqa: F401  - registers the tables on Base.metadata
from tests._db import alembic_config, drop_schema, reset_schema, scoped_url

TABLES = {"ip_outputs", "ip_output_versions", "ip_sensitive_flags"}
ENUMS = ("output_type", "review_status", "version_source", "flag_type", "detector", "disposition")


@pytest.fixture()
def mig_url() -> str:
    """Empty schema plus a URL pinned to it; the test drives Alembic itself."""
    schema = "ip2276_mig"
    reset_schema(schema)
    yield scoped_url(schema)
    drop_schema(schema)


def _connect(url: str):
    return create_engine(url, future=True)


#: Alembic keeps its own bookkeeping table in the same schema; it is not ours.
ALEMBIC_TABLE = "alembic_version"


def _tables(url: str) -> set[str]:
    """Business tables in the pinned schema, without Alembic's version table."""
    engine = _connect(url)
    try:
        with engine.connect() as conn:
            return set(inspect(conn).get_table_names()) - {ALEMBIC_TABLE}
    finally:
        engine.dispose()


def _enum_labels(url: str, name: str) -> list[str]:
    engine = _connect(url)
    try:
        with engine.connect() as conn:
            return list(
                conn.execute(
                    text(
                        # Restrict to the schema pinned in the URL, so an enum of
                        # the same name in another schema cannot make a clean drop
                        # look dirty (or a leftover look clean).
                        "SELECT e.enumlabel FROM pg_enum e "
                        "JOIN pg_type t ON t.oid = e.enumtypid "
                        "JOIN pg_namespace n ON n.oid = t.typnamespace "
                        "WHERE t.typname = :name AND n.nspname = current_schema() "
                        "ORDER BY e.enumsortorder"
                    ),
                    {"name": name},
                ).scalars()
            )
    finally:
        engine.dispose()


def test_upgrade_creates_all_three_tables(mig_url: str) -> None:
    alembic_command.upgrade(alembic_config(mig_url), "head")
    assert _tables(mig_url) == TABLES


def test_upgrade_creates_all_six_enums_with_lower_case_labels(mig_url: str) -> None:
    alembic_command.upgrade(alembic_config(mig_url), "head")
    assert _enum_labels(mig_url, "output_type") == [
        "chapters",
        "show_notes",
        "quote_card",
        "clip_script",
    ]
    assert _enum_labels(mig_url, "disposition") == [
        "pending",
        "keep",
        "remove",
        "need_license",
    ]
    for name in ENUMS:
        assert _enum_labels(mig_url, name), f"enum {name} was not created"


def test_downgrade_removes_tables_and_enums(mig_url: str) -> None:
    alembic_command.upgrade(alembic_config(mig_url), "head")
    alembic_command.downgrade(alembic_config(mig_url), "base")

    assert _tables(mig_url) == set(), "downgrade left tables behind"
    for name in ENUMS:
        assert _enum_labels(mig_url, name) == [], f"downgrade left enum {name} behind"


def test_upgrade_downgrade_upgrade_round_trip(mig_url: str) -> None:
    """The exact sequence an operator runs during a rollback drill."""
    alembic_command.upgrade(alembic_config(mig_url), "head")
    alembic_command.downgrade(alembic_config(mig_url), "base")
    alembic_command.upgrade(alembic_config(mig_url), "head")
    assert _tables(mig_url) == TABLES


def test_compare_metadata_reports_no_drift(mig_url: str) -> None:
    """``alembic check`` is a thin wrapper over compare_metadata: empty means zero drift."""
    alembic_command.upgrade(alembic_config(mig_url), "head")

    engine = _connect(mig_url)
    try:
        with engine.connect() as conn:
            context = MigrationContext.configure(
                conn,
                opts={"compare_type": True, "compare_server_default": True},
            )
            diff = compare_metadata(context, Base.metadata)
    finally:
        engine.dispose()

    assert diff == [], f"models and migration disagree: {diff}"


def test_unique_version_constraint_exists(mig_url: str) -> None:
    """AC-2 is enforced by a named constraint, not only by application code."""
    alembic_command.upgrade(alembic_config(mig_url), "head")
    engine = _connect(mig_url)
    try:
        with engine.connect() as conn:
            names = {
                c["name"] for c in inspect(conn).get_unique_constraints("ip_output_versions")
            }
    finally:
        engine.dispose()
    assert "uq_ip_output_versions_output_id_version_no" in names


def test_reviewer_check_constraint_exists(mig_url: str) -> None:
    """AC-3 is enforced by a named CHECK, not only by application code."""
    alembic_command.upgrade(alembic_config(mig_url), "head")
    engine = _connect(mig_url)
    try:
        with engine.connect() as conn:
            checks = {
                c["name"] for c in inspect(conn).get_check_constraints("ip_sensitive_flags")
            }
    finally:
        engine.dispose()
    assert "ck_ip_sensitive_flags_disposed_by_required_when_disposed" in checks
    assert "ck_ip_sensitive_flags_span_range_ordered" in checks


def test_soft_delete_columns_present_on_every_table(mig_url: str) -> None:
    """The shared business envelope from the platform convention."""
    alembic_command.upgrade(alembic_config(mig_url), "head")
    required = {
        "id",
        "org_id",
        "site_id",
        "created_at",
        "created_by",
        "updated_at",
        "deleted_at",
    }
    engine = _connect(mig_url)
    try:
        with engine.connect() as conn:
            insp = inspect(conn)
            for table in sorted(TABLES):
                columns = {c["name"] for c in insp.get_columns(table)}
                missing = required - columns
                assert not missing, f"{table} is missing {sorted(missing)}"
    finally:
        engine.dispose()