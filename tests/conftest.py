"""Fixtures: a disposable PostgreSQL 16 schema built by the real migration.

The suite runs against a live PostgreSQL 16 instance pointed at by
``IP_TEST_DATABASE_URL`` (see README). A session-scoped schema is created once,
migrated with the production revision, and each test then runs inside a
transaction that is rolled back - so tests never leak rows into each other and
no truncation step is needed.
"""
from __future__ import annotations

import uuid
from collections.abc import Iterator

import pytest
from sqlalchemy import create_engine
from sqlalchemy.engine import Connection, Engine
from sqlalchemy.orm import Session

from tests._db import alembic_config, drop_schema, reset_schema, scoped_url

TEST_SCHEMA = "ip2276_test"


@pytest.fixture(scope="session")
def schema_url() -> Iterator[str]:
    """URL pinned to a freshly migrated schema; dropped when the session ends."""
    reset_schema(TEST_SCHEMA)
    url = scoped_url(TEST_SCHEMA)

    from alembic import command as alembic_command

    alembic_command.upgrade(alembic_config(url), "head")
    yield url
    drop_schema(TEST_SCHEMA)


@pytest.fixture(scope="session")
def engine(schema_url: str) -> Iterator[Engine]:
    eng = create_engine(schema_url, future=True)
    yield eng
    eng.dispose()


@pytest.fixture()
def connection(engine: Engine) -> Iterator[Connection]:
    """One connection whose work is rolled back at the end of the test."""
    with engine.connect() as conn:
        conn.begin()
        try:
            yield conn
        finally:
            # A failed flush (the point of several tests) already ends the
            # transaction; only roll back when one is still open.
            if conn.in_transaction():
                conn.rollback()


@pytest.fixture()
def session(connection: Connection) -> Iterator[Session]:
    """ORM session bound to the rolled-back connection."""
    with Session(bind=connection, future=True) as sess:
        yield sess


@pytest.fixture()
def org_id() -> uuid.UUID:
    return uuid.UUID("11111111-1111-4111-8111-111111111111")


@pytest.fixture()
def project_id() -> uuid.UUID:
    return uuid.UUID("22222222-2222-4222-8222-222222222222")


@pytest.fixture()
def actor_id() -> uuid.UUID:
    return uuid.UUID("33333333-3333-4333-8333-333333333333")