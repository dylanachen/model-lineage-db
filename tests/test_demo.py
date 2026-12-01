"""Check demo readiness, index ownership, and cleanup on normal and failed runs."""

import uuid
from dataclasses import replace

import pymysql
import pytest

from modellineage.app.demo import (
    DEMO_SPEC,
    check_data,
    index_visibility,
    prepared_indexes,
    restore_demo,
)
from modellineage.common.db import fetch
from modellineage.common.sqlfiles import parse_query
from modellineage.experiments.runner import Session
from modellineage.experiments.spec import (
    Condition,
    ExperimentSpec,
    IndexDef,
    IndexRef,
    Variant,
    load_spec,
)


@pytest.fixture
def demo_table(mysql_conn):
    table = f"test_demo_{uuid.uuid4().hex[:12]}"
    fetch(
        mysql_conn,
        f"CREATE TABLE `{table}` (id INT PRIMARY KEY, hub_id VARCHAR(40), likes INT, "
        "downloads_all_time BIGINT, snapshot_date DATE, UNIQUE KEY uk_demo_hub (hub_id))",
    )
    fetch(mysql_conn, f"INSERT INTO `{table}` VALUES (1, 'org/model', 5, 100, '2026-09-23')")
    indexes = (
        IndexDef(table, "ix_demo_test_likes", "likes, downloads_all_time"),
        IndexDef(table, "ix_demo_test_date", "snapshot_date, id"),
    )
    spec = ExperimentSpec(
        name="demo_test",
        title="Demo test",
        query=parse_query(f"SELECT id FROM `{table}`"),
        variants=(Variant("demo", indexes=indexes),),
        conditions=(Condition("default"),),
    )
    try:
        yield Session(lambda: mysql_conn, None), spec, table
    finally:
        fetch(mysql_conn, f"DROP TABLE IF EXISTS `{table}`")


@pytest.mark.parametrize("failure", [None, "query", "interrupt"])
def test_demo_restores_indexes_and_original_visibility(demo_table, failure):
    session, spec, table = demo_table
    original = index_visibility(session.conn)

    def run():
        with prepared_indexes(session, spec):
            current = index_visibility(session.conn)
            assert all(IndexRef(table, i.name) in current for i in spec.variants[0].indexes)
            fetch(session.conn, IndexRef(table, "uk_demo_hub").visibility_sql(False))
            if failure == "query":
                fetch(session.conn, f"SELECT missing_column FROM `{table}`")
            if failure == "interrupt":
                raise KeyboardInterrupt

    if failure == "query":
        with pytest.raises(pymysql.MySQLError):
            run()
    elif failure == "interrupt":
        with pytest.raises(KeyboardInterrupt):
            run()
    else:
        run()
    assert index_visibility(session.conn) == original
    assert fetch(session.conn, f"SELECT id, likes FROM `{table}`")[1] == [(1, 5)]


def test_demo_restores_after_partial_setup(demo_table):
    session, spec, table = demo_table
    original = index_visibility(session.conn)
    variant = replace(
        spec.variants[0],
        indexes=(spec.variants[0].indexes[0], IndexDef(table, "ix_demo_bad", "missing_column")),
    )
    with (
        pytest.raises(pymysql.MySQLError),
        prepared_indexes(session, replace(spec, variants=(variant,))),
    ):
        pass
    assert index_visibility(session.conn) == original


def test_demo_refuses_existing_index_without_changing_it(demo_table):
    session, spec, table = demo_table
    existing = spec.variants[0].indexes[0]
    fetch(session.conn, existing.create_sql)
    fetch(session.conn, IndexRef(table, existing.name).visibility_sql(False))
    original = index_visibility(session.conn)
    with pytest.raises(RuntimeError, match="make demo-restore"), prepared_indexes(session, spec):
        pass
    assert index_visibility(session.conn) == original


def test_demo_recovery_is_repeatable_and_leaves_other_indexes(demo_table):
    session, spec, table = demo_table
    for index in spec.variants[0].indexes:
        fetch(session.conn, index.create_sql)
    fetch(session.conn, f"CREATE INDEX ix_other ON `{table}` (likes)")
    fetch(session.conn, IndexRef(table, "ix_other").visibility_sql(False))
    fetch(session.conn, IndexRef(table, "uk_demo_hub").visibility_sql(False))
    restore_demo(session.conn, spec)
    restore_demo(session.conn, spec)
    remaining = index_visibility(session.conn)
    assert all(IndexRef(table, i.name) not in remaining for i in spec.variants[0].indexes)
    assert remaining[IndexRef(table, "uk_demo_hub")]
    assert not remaining[IndexRef(table, "ix_other")]


@pytest.mark.parametrize("wrong", ["columns", "unique"])
def test_demo_recovery_checks_all_definitions_before_dropping(demo_table, wrong):
    session, spec, table = demo_table
    first, second = spec.variants[0].indexes
    fetch(session.conn, first.create_sql)
    sql = (
        second.create_sql.replace("snapshot_date, id", "id, snapshot_date")
        if wrong == "columns"
        else second.create_sql.replace("CREATE INDEX", "CREATE UNIQUE INDEX")
    )
    fetch(session.conn, sql)
    original = index_visibility(session.conn)
    with pytest.raises(RuntimeError, match="definition differs"):
        restore_demo(session.conn, spec)
    assert index_visibility(session.conn) == original


def test_demo_readiness_with_loaded_data(mysql_conn):
    original = index_visibility(mysql_conn)
    check_data(mysql_conn, load_spec(DEMO_SPEC))
    assert index_visibility(mysql_conn) == original


@pytest.mark.parametrize("columns", ["likes DESC", "hub_id(5)"])
def test_demo_limits_recovery_to_plain_ascending_indexes(demo_table, columns):
    session, spec, table = demo_table
    original = index_visibility(session.conn)
    variant = Variant("demo", indexes=(IndexDef(table, "ix_demo_test", columns),))
    with (
        pytest.raises(ValueError, match="plain ascending"),
        prepared_indexes(session, replace(spec, variants=(variant,))),
    ):
        pass
    assert index_visibility(session.conn) == original


def test_demo_readiness_reports_missing_tables(monkeypatch):
    monkeypatch.setattr("modellineage.app.demo.fetch", lambda *args: ([], []))
    with pytest.raises(RuntimeError, match="Missing tables"):
        check_data(object(), load_spec(DEMO_SPEC))
