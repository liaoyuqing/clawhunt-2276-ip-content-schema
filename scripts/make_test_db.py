"""Create (or recreate) the database named in the URL you are about to test with.

Usage - the target URL is read from the same variable the tests use, so there is
exactly one place to configure a connection and no host or password is written
into this file:

    python scripts/make_test_db.py            # recreate the database in IP_TEST_DATABASE_URL
    python scripts/make_test_db.py --keep     # create it only if it is missing

The script connects to the ``postgres`` maintenance database on the same server
and drops/recreates the target. It refuses to run against the maintenance
database itself.
"""
from __future__ import annotations

import argparse
import os
import sys

import psycopg
from sqlalchemy.engine import make_url


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--keep", action="store_true", help="do not drop an existing database")
    parser.add_argument("--url-var", default="IP_TEST_DATABASE_URL", help="environment variable holding the target URL")
    args = parser.parse_args()

    raw = os.environ.get(args.url_var, "").strip()
    if not raw:
        print(f"{args.url_var} is not set", file=sys.stderr)
        return 2

    url = make_url(raw)
    target = url.database
    if not target or target == "postgres":
        print("refusing to recreate the maintenance database", file=sys.stderr)
        return 2

    conninfo = {
        "host": url.host,
        "port": url.port or 5432,
        "user": url.username,
        "password": url.password,
        "dbname": "postgres",
        "connect_timeout": 15,
    }
    with psycopg.connect(**conninfo, autocommit=True) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT 1 FROM pg_database WHERE datname = %s", (target,))
            exists = cur.fetchone() is not None
            if exists and args.keep:
                print(f"database already present, kept: {target}")
            else:
                if exists:
                    cur.execute('DROP DATABASE IF EXISTS "' + target + '" WITH (FORCE)')
                cur.execute('CREATE DATABASE "' + target + '"')
                print(f"database recreated: {target}")
            cur.execute("SELECT version()")
            print("server:", cur.fetchone()[0].split(",")[0])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
