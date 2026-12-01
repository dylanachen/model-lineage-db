"""Check demo data, run Streamlit with temporary indexes, and recover after an interruption."""

from __future__ import annotations

import argparse
import signal
import subprocess
import sys
from collections.abc import Iterator
from contextlib import ExitStack, closing, contextmanager

import pymysql
from pymysql.connections import Connection

from modellineage.common.config import PROJECT_ROOT, load_settings
from modellineage.common.db import fetch, open_connection, scalar
from modellineage.common.log import get_logger
from modellineage.database.load_tables import TABLE_ORDER
from modellineage.experiments.runner import Session, _apply_variant
from modellineage.experiments.spec import ExperimentSpec, IndexRef, Variant, load_spec

log = get_logger(__name__)
DEMO_SPEC = PROJECT_ROOT / "experiments/specs/demo_indexes.toml"
APP = PROJECT_ROOT / "src/modellineage/app/streamlit_app.py"


def demo_variant(spec: ExperimentSpec) -> Variant:
    if len(spec.variants) != 1:
        raise ValueError("The demo spec needs one index-only variant.")
    variant = spec.variants[0]
    if not variant.indexes or variant.invisible or variant.histograms:
        raise ValueError("The demo spec needs one index-only variant.")
    if any(not index.name.startswith("ix_demo_") for index in variant.indexes):
        raise ValueError("Demo index names must start with ix_demo_.")
    if any(
        not column.strip().isidentifier()
        for index in variant.indexes
        for column in index.columns.split(",")
    ):
        raise ValueError("Demo indexes must use plain ascending column names.")
    return variant


def index_visibility(conn: Connection) -> dict[IndexRef, bool]:
    _, rows = fetch(
        conn,
        "SELECT DISTINCT table_name, index_name, is_visible FROM information_schema.statistics "
        "WHERE table_schema = DATABASE() AND index_name <> 'PRIMARY'",
    )
    return {IndexRef(table, name): visible == "YES" for table, name, visible in rows}


def restore_visibility(conn: Connection, original: dict[IndexRef, bool]) -> None:
    current = index_visibility(conn)
    for ref, visible in original.items():
        if current.get(ref) != visible:
            fetch(conn, ref.visibility_sql(visible))


def check_data(conn: Connection, spec: ExperimentSpec) -> None:
    tables = {
        row[0]
        for row in fetch(
            conn,
            "SELECT table_name FROM information_schema.tables WHERE table_schema = DATABASE()",
        )[1]
    }
    missing = set(TABLE_ORDER) - tables
    if missing:
        raise RuntimeError(
            f"Missing tables: {', '.join(sorted(missing))}. Build the database first."
        )
    for table in ("model", "model_lineage", "model_snapshot"):
        if scalar(conn, f"SELECT 1 FROM `{table}` LIMIT 1") is None:
            raise RuntimeError(f"{table} is empty. Finish loading the project data first.")
    rows = fetch(conn, spec.query.sql, spec.query.bind(spec.params))[1]
    if not rows:
        raise RuntimeError("The demo snapshot date has no rows. Check the loaded weekly history.")
    log.info(
        "MySQL %s: required tables and demo snapshot are ready.", scalar(conn, "SELECT VERSION()")
    )


@contextmanager
def prepared_indexes(session: Session, spec: ExperimentSpec) -> Iterator[None]:
    original = index_visibility(session.conn)
    for index in demo_variant(spec).indexes:
        if IndexRef(index.table, index.name) in original:
            raise RuntimeError(
                f"Demo index {index.table}.{index.name} already exists. "
                "Stop any running demo, then run make demo-restore followed by make demo."
            )
    with ExitStack() as undo:
        undo.callback(restore_visibility, session.conn, original)
        _apply_variant(undo, session, demo_variant(spec))
        yield


def restore_demo(conn: Connection, spec: ExperimentSpec) -> None:
    """Remove matching reserved indexes and reset baseline FK/UNIQUE visibility."""
    present = []
    for index in demo_variant(spec).indexes:
        rows = fetch(
            conn,
            "SELECT column_name, non_unique, collation, sub_part "
            "FROM information_schema.statistics "
            "WHERE table_schema = DATABASE() AND table_name = %s AND index_name = %s "
            "ORDER BY seq_in_index",
            (index.table, index.name),
        )[1]
        expected = [(column.strip(), 1, "A", None) for column in index.columns.split(",")]
        if rows and rows != expected:
            raise RuntimeError(f"Refusing to drop {index.name}: definition differs from the spec.")
        if rows:
            present.append(index)
    for index in reversed(present):
        fetch(conn, index.drop_sql)
    baseline = {ref: True for ref in index_visibility(conn) if ref.name.startswith(("fk_", "uk_"))}
    restore_visibility(conn, baseline)
    log.info("Demo indexes removed; baseline FK and UNIQUE indexes are visible.")


def launch_app(port: int, headless: bool) -> None:
    command = [
        sys.executable,
        "-m",
        "streamlit",
        "run",
        str(APP),
        "--server.address=127.0.0.1",
        f"--server.port={port}",
        f"--server.headless={str(headless).lower()}",
        "--browser.gatherUsageStats=false",
    ]
    with subprocess.Popen(command) as child:
        try:
            if code := child.wait():
                raise RuntimeError(f"Streamlit exited with status {code}.")
        finally:
            if child.poll() is None:
                child.terminate()
                try:
                    child.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    child.kill()
                    child.wait()


def stop(signum: int, frame: object) -> None:
    raise KeyboardInterrupt


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("check", "run", "restore"))
    parser.add_argument("--port", type=int, default=8501)
    parser.add_argument("--headless", action="store_true")
    args = parser.parse_args(argv)
    spec = load_spec(DEMO_SPEC)
    settings = load_settings()
    signal.signal(signal.SIGTERM, stop)
    try:
        with closing(Session(lambda: open_connection(settings.mysql), None)) as session:
            if args.action == "restore":
                restore_demo(session.conn, spec)
            else:
                check_data(session.conn, spec)
                if args.action == "run":
                    with prepared_indexes(session, spec):
                        log.info("Demo ready. Stop with Ctrl+C to restore the original indexes.")
                        launch_app(args.port, args.headless)
    except KeyboardInterrupt:
        log.info("Demo stopped; index cleanup finished.")
    except (pymysql.MySQLError, RuntimeError, ValueError, OSError) as exc:
        raise SystemExit(str(exc)) from None


if __name__ == "__main__":
    main()
