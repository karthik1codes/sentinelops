r"""Verify DATABASE_URL connectivity and Alembic revision.

Run on Windows CMD:
    set PYTHONPATH=.
    python scripts\check_database.py

The password is never printed.
"""

from __future__ import annotations

import sys
from urllib.parse import urlsplit, urlunsplit

from sqlalchemy import create_engine, inspect, text

from backend.core.config import get_settings


def masked_url(url: str) -> str:
    parts = urlsplit(url)
    netloc = parts.netloc
    if "@" in netloc:
        userinfo, host = netloc.rsplit("@", 1)
        user = userinfo.split(":", 1)[0]
        netloc = f"{user}:***@{host}"
    return urlunsplit((parts.scheme, netloc, parts.path, "", ""))


def main() -> int:
    settings = get_settings()
    print(f"URL: {masked_url(settings.database_url)}")
    try:
        engine = create_engine(settings.database_url, pool_pre_ping=True)
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
            inspector = inspect(connection)
            tables = set(inspector.get_table_names())
            revision = None
            if "alembic_version" in tables:
                revision = connection.execute(text("SELECT version_num FROM alembic_version")).scalar()
        print("Connection: OK (SELECT 1 succeeded)")
        print(f"Tables: {len(tables)}")
        print(f"Alembic revision: {revision or 'NONE — run alembic upgrade head'}")
        required = {
            "investigations", "evidence_items", "agent_findings",
            "execution_events", "remediation_recommendations", "tool_execution_audits",
        }
        missing = required - tables
        if missing:
            print(f"MISSING TABLES: {', '.join(sorted(missing))}")
            return 1
        if revision != "0001_initial_schema":
            print("Migration not at head — run: alembic upgrade head")
            return 1
        print("Database is ready for SentinelOps.")
        return 0
    except Exception as exc:  # noqa: BLE001
        print(f"Connection FAILED: {type(exc).__name__}: {str(exc)[:400]}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
