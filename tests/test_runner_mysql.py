"""Opt-in MySQL checks using isolated fixture tables that are removed after each test."""

import uuid
from contextlib import ExitStack
from types import SimpleNamespace

import pymysql
import pytest

from modellineage.common.db import fetch
from modellineage.common.sqlfiles import parse_query
from modellineage.experiments import runner
from modellineage.experiments.spec import Condition, ExperimentSpec, IndexDef, IndexRef, Variant


@pytest.fixture
def mysql_tables(mysql_conn):
    session = runner.Session(lambda: mysql_conn, None)
    suffix = uuid.uuid4().hex[:12]
    parent = f"test_runner_parent_{suffix}"
    child = f"test_runner_child_{suffix}"
    fk = f"fk_{suffix}"
    try:
        fetch(session.conn, f"CREATE TABLE `{parent}` (id INT PRIMARY KEY) ENGINE=InnoDB")
        fetch(
            session.conn,
            f"CREATE TABLE `{child}` (id INT PRIMARY KEY, hub_id VARCHAR(40) UNIQUE, "
            "task_id INT, created_at DATE, likes INT, "
            f"CONSTRAINT `{fk}` FOREIGN KEY (task_id) REFERENCES `{parent}` (id)) ENGINE=InnoDB",
        )
        fetch(session.conn, f"INSERT INTO `{parent}` VALUES (1)")
        fetch(
            session.conn,
            f"INSERT INTO `{child}` VALUES "
            "(1, 'org/one', 1, '2026-01-01', 2), (2, 'org/two', 1, '2026-01-02', 5)",
        )
        yield SimpleNamespace(session=session, child=child, fk=fk)
    finally:
        fetch(session.conn, f"DROP TABLE IF EXISTS `{child}`")
        fetch(session.conn, f"DROP TABLE IF EXISTS `{parent}`")


def index_definitions(conn, table):
    _, rows = fetch(
        conn,
        "SELECT index_name, non_unique, seq_in_index, column_name, collation, is_visible "
        "FROM information_schema.statistics WHERE table_schema = DATABASE() AND table_name = %s "
        "ORDER BY index_name, seq_in_index",
        (table,),
    )
    return rows


@pytest.mark.parametrize("failure", ["create", "hide", "query", None])
def test_mysql_restores_baseline_after_variant(mysql_tables, tmp_path, failure):
    fixture = mysql_tables
    session = fixture.session
    before = index_definitions(session.conn, fixture.child)
    indexes = [IndexDef(fixture.child, "ix_task_date", "task_id, created_at")]
    if failure == "create":
        indexes.append(IndexDef(fixture.child, "ix_invalid", "missing_column"))
    variant = Variant(
        "composite",
        indexes=tuple(indexes),
        invisible=(IndexRef(fixture.child, "missing_index" if failure == "hide" else "hub_id"),),
        session={"sort_buffer_size": 32768},
    )
    condition = Condition("default")
    column = "missing_column" if failure == "query" else "id"
    query = parse_query(f"SELECT {column} FROM `{fixture.child}` ORDER BY likes DESC")
    spec = ExperimentSpec(
        name="restoration",
        title="Restoration",
        query=query,
        variants=(variant,),
        conditions=(condition,),
        repetitions=2,
        warmup=0,
    )
    fetch(session.conn, "SET SESSION sort_buffer_size = 131072")
    original_sort_buffer = 131072

    def run():
        with ExitStack() as undo:
            changes = runner._apply_variant(undo, session, variant)
            assert changes["implicit_indexes_replaced"] == [f"{fixture.child}.{fixture.fk}"]
            result = runner._run_cell(session, spec, variant, condition, tmp_path)
            assert result["rows_returned"] == 2

    if failure == "hide":
        with pytest.raises(RuntimeError, match="missing_index"):
            run()
    elif failure:
        with pytest.raises(pymysql.MySQLError, match="missing_column"):
            run()
    else:
        run()

    assert index_definitions(session.conn, fixture.child) == before
    assert fetch(session.conn, "SELECT @@session.sort_buffer_size")[1][0][0] == original_sort_buffer
    _, rows = fetch(session.conn, f"SELECT id, likes FROM `{fixture.child}` ORDER BY id")
    assert rows == [(1, 2), (2, 5)]
