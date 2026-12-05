#!/usr/bin/env python3
"""
Copy admin tables from legacy lucky_admin → platform (same Postgres host).
Run once after backing up both databases. Safe to re-run (duplicate keys are skipped).

Usage:
  cd platform-api
  python scripts/merge_lucky_admin_into_platform.py

Or override URLs:
  SOURCE_URL=postgresql://PRANICKA:Lucky%407799@localhost:5432/lucky_admin \\
  TARGET_URL=postgresql://PRANICKA:Lucky%407799@localhost:5432/platform \\
  python scripts/merge_lucky_admin_into_platform.py
"""
from __future__ import annotations

import os
import subprocess
import sys

DEFAULT_SOURCE = "postgresql://PRANICKA:Lucky%407799@localhost:5432/lucky_admin"
DEFAULT_TARGET = "postgresql://PRANICKA:Lucky%407799@localhost:5432/platform"

ADMIN_TABLES = (
    "accounts",
    "invitations",
    "tenant_portal_users",
    "admin_portal_sessions",
)


def db_exists(url: str) -> bool:
    check = subprocess.run(
        ["psql", url, "-tAc", "SELECT 1"],
        capture_output=True,
        text=True,
    )
    return check.returncode == 0


def row_count(url: str, table: str) -> int | None:
    out = subprocess.run(
        ["psql", url, "-tAc", f"SELECT count(*) FROM {table}"],
        capture_output=True,
        text=True,
    )
    if out.returncode != 0:
        return None
    try:
        return int(out.stdout.strip())
    except ValueError:
        return None


def ensure_admin_tables(target: str) -> None:
    """Ensure target has admin tables (FastAPI create_all layout)."""
    init_sql = """
    SELECT 1 FROM information_schema.tables WHERE table_schema = 'public' AND table_name = 'accounts';
    """
    out = subprocess.run(["psql", target, "-tAc", init_sql], capture_output=True, text=True)
    if out.stdout.strip() == "1":
        return
    print(
        "Target is missing admin tables. Start the FastAPI service once (api/) (create_all) "
        "or restore schema before merging data.",
        file=sys.stderr,
    )
    sys.exit(1)


def main() -> int:
    source = os.environ.get("SOURCE_URL", DEFAULT_SOURCE).strip()
    target = os.environ.get("TARGET_URL", DEFAULT_TARGET).strip()

    if not db_exists(target):
        print(f"Target database is not reachable: {target}", file=sys.stderr)
        return 1

    ensure_admin_tables(target)

    if not db_exists(source):
        print("No lucky_admin database found — assuming data is already on `platform`.")
        for table in ADMIN_TABLES:
            n = row_count(target, table)
            print(f"  {table}: {n if n is not None else '(missing)'} rows")
        print("Done (nothing to merge).")
        return 0

    print(f"Source: {source}")
    print(f"Target: {target}")
    for table in ADMIN_TABLES:
        print(f"Merging {table}...")
        dump = subprocess.run(
            ["pg_dump", "--data-only", "--table", table, source],
            check=False,
            capture_output=True,
            text=True,
        )
        if dump.returncode != 0:
            print(f"  Skip {table}: {dump.stderr[:200]}", file=sys.stderr)
            continue
        if not dump.stdout.strip():
            print("  (empty)")
            continue
        load = subprocess.run(
            ["psql", target],
            input=dump.stdout,
            text=True,
            capture_output=True,
        )
        err = load.stderr or ""
        if load.returncode != 0 and "duplicate key" not in err and "already exists" not in err:
            print(err, file=sys.stderr)
            return load.returncode
        after = row_count(target, table)
        print(f"  → {after} rows on platform")

    print(
        "\nNext: set DATABASE_URL=.../platform everywhere, then optional:\n"
        "  psql postgres -c \"DROP DATABASE lucky_admin;\""
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())