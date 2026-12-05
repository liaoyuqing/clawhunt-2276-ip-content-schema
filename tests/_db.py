"""Test-database plumbing shared by the suites.

The tests must not depend on the search_path of whoever runs them: Alembic
opens its own connection from a URL, so a ``SET search_path`` issued on a
different connection is invisible to it. Instead every test run pins the schema
inside the URL itself (``?options=-csearch_path=...``), which every connection
made from that URL inherits - including the one Alembic creates.
"""
from __future__ import annotations

import os
from pathlib import Path

from sqlalchemy import create_engine, text
from sqlalchemy.engine import URL, make_url

ROOT = Path(__file__).resolve().parent.parent

#: Enum types this work order owns; cleared from ``public`` before a run so a
#: type left by an interrupted run cannot make ``CREATE TYPE`` fail.
OWNED_ENUMS = (
    "output_type",
    "review_status",
    "version_source",
    "flag_type",
    "detector",
    "disposition",
)


def base_url() -> str:
    """Database URL from the environment, or skip the whole module."""
    url = os.environ.get("IP_TEST_DATABASE_URL", "").strip()
    if not url:
        import pytest

        pytest.skip(
            "IP_TEST_DATABASE_URL is not set; see README section Running the tests",
            allow_module_level=True,
        )
    return url


def scoped_url(schema: str) -> str:
    """Base URL with ``search_path`` pinned to ``schema`` for every connection."""
    url: URL = make_url(base_url())
    return url.update_query_dict({"options": "-csearch_path=" + schema}).render_as_string(
        hide_password=False
    )


def reset_schema(schema: str) -> None:
    """Drop and recreate ``schema`` so a run starts from an empty database."""
    engine = create_engine(base_url(), future=True)
    try:
        with engine.connect() as conn:
            conn.execute(text("DROP SCHEMA IF EXISTS " + _q(schema) + " CASCADE"))
            conn.execute(text("CREATE SCHEMA " + _q(schema)))
            for enum_name in OWNED_ENUMS:
                conn.execute(
                    text("DROP TYPE IF EXISTS public." + _q(enum_name) + " CASCADE")
                )
            conn.commit()
    finally:
        engine.dispose()


def drop_schema(schema: str) -> None:
    engine = create_engine(base_url(), future=True)
    try:
        with engine.connect() as conn:
            conn.execute(text("DROP SCHEMA IF EXISTS " + _q(schema) + " CASCADE"))
            conn.commit()
    finally:
        engine.dispose()


def _q(identifier: str) -> str:
    """Quote an identifier (the names here are constants, but quoting is cheap)."""
    return '"' + identifier.replace('"', '""') + '"'


def alembic_config(url: str):
    """Alembic config whose URL comes from ``url`` (env.py reads IP_DATABASE_URL)."""
    from alembic.config import Config

    os.environ["IP_DATABASE_URL"] = url
    config = Config(str(ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(ROOT / "migrations"))
    return config
