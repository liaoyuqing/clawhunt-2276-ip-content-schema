"""Produce the AC evidence logs under ``evidence/``.

Run from the repository root with a live PostgreSQL 16 reachable through
``IP_TEST_DATABASE_URL`` (see README). Every command below is executed for real;
the script only captures the exit code and the combined output.

    python scripts/run_evidence.py

Nothing here is hand-written: if a step fails, its log records the failure and
the script exits non-zero.
"""
from __future__ import annotations

import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EVIDENCE = ROOT / "evidence"
SCHEMA = "ip2276_evidence"


def scoped_url(schema: str) -> str:
    sys.path.insert(0, str(ROOT))
    from tests._db import scoped_url as _scoped  # reuse one implementation

    return _scoped(schema)


def run(command: list[str], env: dict[str, str], log: Path, title: str) -> int:
    """Execute one command, append its output to ``log``, return the exit code."""
    started = datetime.now(timezone.utc)
    proc = subprocess.run(
        command,
        cwd=str(ROOT),
        env={**os.environ, **env},
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    elapsed = (datetime.now(timezone.utc) - started).total_seconds()
    # Log the module invocation, not the interpreter's install path: the log
    # ships in the repository and must not carry a machine-specific directory.
    shown = ["python"] + [part for part in command[1:]]
    with log.open("a", encoding="utf-8") as handle:
        handle.write(f"$ {' '.join(shown)}\n")
        handle.write(f"# {title}\n")
        handle.write(proc.stdout)
        if proc.stderr:
            handle.write(proc.stderr)
        handle.write(f"\nEXIT={proc.returncode}  ELAPSED={elapsed:.1f}s\n")
        handle.write("-" * 78 + "\n")
    return proc.returncode


def main() -> int:
    EVIDENCE.mkdir(exist_ok=True)
    url = os.environ.get("IP_TEST_DATABASE_URL", "").strip()
    if not url:
        print("IP_TEST_DATABASE_URL is not set", file=sys.stderr)
        return 2

    sys.path.insert(0, str(ROOT))
    from tests._db import reset_schema, drop_schema

    reset_schema(SCHEMA)
    mig_url = scoped_url(SCHEMA)
    env = {"IP_DATABASE_URL": mig_url}

    alembic_log = EVIDENCE / "ac1-alembic-roundtrip.log"
    alembic_log.write_text("", encoding="utf-8")

    codes = []
    codes.append(run([sys.executable, "-m", "alembic", "upgrade", "head"], env, alembic_log,
                     "AC-1 step 1: upgrade from an empty schema to head"))
    codes.append(run([sys.executable, "-m", "alembic", "check"], env, alembic_log,
                     "AC-1 step 2: alembic check - must report no new upgrade operations"))
    codes.append(run([sys.executable, "-m", "alembic", "downgrade", "base"], env, alembic_log,
                     "AC-1 step 3: downgrade back to base"))
    codes.append(run([sys.executable, "-m", "alembic", "upgrade", "head"], env, alembic_log,
                     "AC-1 step 4: upgrade again after the downgrade"))
    codes.append(run([sys.executable, "-m", "alembic", "current"], env, alembic_log,
                     "AC-1 step 5: current revision after the round trip"))
    drop_schema(SCHEMA)

    pytest_log = EVIDENCE / "pytest.log"
    pytest_log.write_text("", encoding="utf-8")
    codes.append(run(
        [sys.executable, "-m", "pytest", "tests", "-v", "--no-header"],
        {"IP_TEST_DATABASE_URL": url},
        pytest_log,
        "full suite against PostgreSQL 16",
    ))

    print(f"evidence written to {EVIDENCE}")
    return 0 if all(code == 0 for code in codes) else 1


if __name__ == "__main__":
    raise SystemExit(main())
