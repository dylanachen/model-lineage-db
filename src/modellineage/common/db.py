"""MySQL access helpers built on PyMySQL.

Usage::

    from modellineage.common.config import load_settings
    from modellineage.common.db import connect, fetch

    with connect(load_settings().mysql) as conn:
        columns, rows = fetch(conn, "SELECT COUNT(*) FROM model")
"""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from typing import Any

import pymysql
from pymysql.connections import Connection

from modellineage.common.config import MySQLSettings
from modellineage.common.sqlfiles import split_statements


def open_connection(
    settings: MySQLSettings,
    *,
    use_database: bool = True,
    local_infile: bool = False,
    autocommit: bool = True,
) -> Connection:
    """Open a connection the caller must close. Prefer `connect()` unless you manage lifetime."""
    return pymysql.connect(
        host=settings.host,
        port=settings.port,
        user=settings.user,
        password=settings.password,  # read from settings, never logged
        database=settings.database if use_database else None,
        charset="utf8mb4",
        local_infile=local_infile,
        autocommit=autocommit,
    )


@contextmanager
def connect(settings: MySQLSettings, **kwargs) -> Iterator[Connection]:
    """Context-managed connection that is always closed. Accepts `open_connection` options."""
    conn = open_connection(settings, **kwargs)
    try:
        yield conn
    finally:
        conn.close()


def fetch(conn: Connection, sql: str, params: Any = None) -> tuple[list[str], list[tuple]]:
    """Run a statement and return (column names, rows). Rows is empty for non-SELECTs."""
    with conn.cursor() as cur:
        cur.execute(sql, params)
        columns = [d[0] for d in cur.description] if cur.description else []
        return columns, list(cur.fetchall()) if cur.description else []


def scalar(conn: Connection, sql: str, params: Any = None) -> Any:
    """First column of the first row, or None."""
    _, rows = fetch(conn, sql, params)
    return rows[0][0] if rows else None


def execute_script(conn: Connection, script: str) -> int:
    """Execute every statement in a SQL script; returns how many were run."""
    statements = split_statements(script)
    with conn.cursor() as cur:
        for statement in statements:
            cur.execute(statement)
    return len(statements)


def session_status(conn: Connection, names: Sequence[str]) -> dict[str, int]:
    """Selected SESSION status counters (e.g. Handler_read_next, Sort_merge_passes)."""
    placeholders = ", ".join(["%s"] * len(names))
    _, rows = fetch(
        conn, f"SHOW SESSION STATUS WHERE Variable_name IN ({placeholders})", list(names)
    )
    return {name: int(value) for name, value in rows}


def server_variables(conn: Connection, names: Sequence[str]) -> dict[str, str]:
    """Selected server/session variables, for recording the measurement environment."""
    placeholders = ", ".join(["%s"] * len(names))
    _, rows = fetch(conn, f"SHOW VARIABLES WHERE Variable_name IN ({placeholders})", list(names))
    return dict(rows)
