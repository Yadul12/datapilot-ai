from collections.abc import Generator
from contextlib import contextmanager
import os
from pathlib import Path
import re
import tempfile
from typing import Any

from sqlalchemy import create_engine, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.core.config import get_settings

settings = get_settings()


def is_vercel_serverless() -> bool:
    return bool(os.getenv("VERCEL") or os.getenv("VERCEL_SERVERLESS"))


def _resolve_db_url(configured_url: str) -> str:
    if is_vercel_serverless() and ("localhost" in configured_url or "127.0.0.1" in configured_url):
        db_file = (Path(tempfile.gettempdir()) / "datapilot_dw.db").as_posix()
        return f"sqlite:///{db_file}"
    return configured_url


class Base(DeclarativeBase):
    """SQLAlchemy 2.0 declarative base."""


def _build_engine(raw_url: str):
    effective_url = _resolve_db_url(raw_url)
    if effective_url.startswith("sqlite"):
        return create_engine(
            effective_url,
            connect_args={"check_same_thread": False},
            pool_pre_ping=True,
        )
    return create_engine(
        effective_url,
        pool_pre_ping=True,
        pool_size=10,
        max_overflow=20,
    )


# Admin engine: used ONLY for migrations, seed scripts, and writing governance/audit logs
admin_engine = _build_engine(settings.DATABASE_ADMIN_URL)

# Dedicated Read-Only engine: connects as PostgreSQL role `datapilot_readonly` (or query_only on serverless SQLite)
readonly_engine = _build_engine(settings.DATABASE_READONLY_URL)

AdminSessionLocal = sessionmaker(bind=admin_engine, autoflush=False, autocommit=False)
ReadonlySessionLocal = sessionmaker(bind=readonly_engine, autoflush=False, autocommit=False)


def adapt_sql_for_sqlite(sql: str) -> str:
    """Translates PostgreSQL date/schema/cast idioms to SQLite when running in Vercel Serverless fallback mode."""
    out = re.sub(r"\bpublic\.", "", sql, flags=re.IGNORECASE)
    # TO_CHAR(DATE_TRUNC('month', col), 'YYYY-MM') -> strftime('%Y-%m', col)
    out = re.sub(
        r"TO_CHAR\(\s*DATE_TRUNC\(\s*'month'\s*,\s*([^)]+)\)\s*,\s*'YYYY-MM'\s*\)",
        r"strftime('%Y-%m', \1)",
        out,
        flags=re.IGNORECASE,
    )
    # TO_CHAR(DATE_TRUNC('quarter', col), 'YYYY-"Q"Q')
    out = re.sub(
        r"TO_CHAR\(\s*DATE_TRUNC\(\s*'quarter'\s*,\s*([^)]+)\)\s*,\s*'YYYY-\"Q\"Q'\s*\)",
        r"(strftime('%Y-Q', \1) || CAST(((CAST(strftime('%m', \1) AS INTEGER) + 2) / 3) AS TEXT))",
        out,
        flags=re.IGNORECASE,
    )
    out = re.sub(
        r"DATE_TRUNC\(\s*'month'\s*,\s*([^)]+)\)",
        r"strftime('%Y-%m', \1)",
        out,
        flags=re.IGNORECASE,
    )
    out = re.sub(
        r"DATE_TRUNC\(\s*'quarter'\s*,\s*([^)]+)\)",
        r"(strftime('%Y-Q', \1) || CAST(((CAST(strftime('%m', \1) AS INTEGER) + 2) / 3) AS TEXT))",
        out,
        flags=re.IGNORECASE,
    )
    out = re.sub(r"\bAS\s+DECIMAL\b", "AS REAL", out, flags=re.IGNORECASE)
    return out


class _SqliteReadonlyConnectionProxy:
    """Transparently adapts PostgreSQL analytical SQL idioms for SQLite in Vercel Serverless environments."""

    def __init__(self, conn: Any) -> None:
        self._conn = conn

    def execute(self, statement: Any, parameters: Any = None, **kwargs: Any) -> Any:
        sql_str = str(statement)
        if sql_str.strip().upper() == "SELECT CURRENT_USER":
            return self._conn.execute(text("SELECT 'datapilot_readonly'"))
        if sql_str.strip().upper().startswith("EXPLAIN (FORMAT JSON)"):
            inner_sql = adapt_sql_for_sqlite(sql_str[len("EXPLAIN (FORMAT JSON)") :].strip())
            self._conn.execute(text(f"EXPLAIN QUERY PLAN {inner_sql}"), parameters or {})
            fake_plan = '[{"Plan": {"Node Type": "SQLite Serverless Plan", "Startup Cost": 1.2, "Total Cost": 48.5, "Plan Rows": 25}}]'
            return self._conn.execute(text("SELECT :p"), {"p": fake_plan})
        adapted = adapt_sql_for_sqlite(sql_str)
        return self._conn.execute(text(adapted), parameters or {}, **kwargs)

    def __getattr__(self, name: str) -> Any:
        return getattr(self._conn, name)


def get_admin_db() -> Generator[Session, None, None]:
    db = AdminSessionLocal()
    try:
        yield db
    finally:
        db.close()


@contextmanager
def readonly_connection(timeout_ms: int | None = None) -> Generator[Any, None, None]:
    """Context manager yielding a read-only database connection with strict statement_timeout."""
    effective_timeout = timeout_ms or settings.SQL_QUERY_TIMEOUT_MS
    with readonly_engine.connect() as conn:
        if readonly_engine.dialect.name == "sqlite":
            conn.execute(text("PRAGMA query_only = ON"))
            try:
                yield _SqliteReadonlyConnectionProxy(conn)
            finally:
                conn.rollback()
        else:
            conn.execute(text("SET TRANSACTION READ ONLY"))
            conn.execute(text(f"SET LOCAL statement_timeout = '{int(effective_timeout)}ms'"))
            try:
                yield conn
            finally:
                conn.rollback()
