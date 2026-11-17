"""Check workload answers on a small graph with ties, a merge, and a cycle."""

import re
import uuid
from contextlib import ExitStack
from dataclasses import replace

import pytest

from modellineage.common.config import SQL_DIR
from modellineage.common.db import fetch
from modellineage.common.sqlfiles import load_query
from modellineage.experiments.runner import Session, _apply_variant
from modellineage.experiments.spec import IndexDef, Variant


@pytest.fixture
def workload(mysql_conn):
    prefix = f"test_query_{uuid.uuid4().hex[:8]}_"
    tables = {name: prefix + name for name in ("author", "task", "model", "model_lineage")}
    try:
        for name, table in tables.items():
            fetch(mysql_conn, f"CREATE TABLE `{table}` LIKE `{name}`")
        fetch(mysql_conn, f"INSERT INTO `{tables['author']}` VALUES (1, 'org')")
        fetch(
            mysql_conn,
            f"INSERT INTO `{tables['task']}` VALUES (1, 'text-generation'), (2, 'graph-ml')",
        )
        fetch(
            mysql_conn,
            f"INSERT INTO `{tables['model']}` "
            "(model_id, hub_id, author_id, task_id, derivation, created_at, last_modified, "
            "downloads_30d, downloads_all_time, likes) VALUES "
            "(1, 'org/base', 1, 1, NULL, '2022-03-02', '2025-01-01', 100, 10000, 9), "
            "(2, 'org/adapter', 1, 1, 'adapter', '2025-01-01', '2025-01-01', 50, 20000, 5), "
            "(3, 'org/quantized', 1, 1, 'quantized', '2025-01-02', '2025-01-02', 50, 20000, 5), "
            "(4, 'org/merge', 1, 2, 'merge', '2025-01-03', '2025-01-03', 10, 1000, 1), "
            "(5, 'org/finetune', 1, NULL, 'finetune', '2025-01-04', '2025-01-04', 5, 500, 0), "
            "(6, 'org/isolated', 1, 1, NULL, '2024-01-01', '2025-01-01', 0, 0, 0)",
        )
        fetch(
            mysql_conn,
            f"INSERT INTO `{tables['model_lineage']}` VALUES "
            "(2, 1), (3, 1), (4, 2), (4, 3), (5, 4), (2, 5)",
        )

        def query(filename):
            query = load_query(SQL_DIR / "queries" / filename)
            sql = re.sub(
                r"\b(FROM|JOIN)\s+(author|task|model|model_lineage)\b",
                lambda m: f"{m[1]} `{tables[m[2]]}`",
                query.sql,
            )
            return replace(query, sql=sql)

        yield mysql_conn, tables, query
    finally:
        for table in reversed(list(tables.values())):
            fetch(mysql_conn, f"DROP TABLE IF EXISTS `{table}`")


def test_task_ranking_filters_and_breaks_ties(workload):
    conn, _, query = workload
    q = query("q01_top_models_for_task.sql")
    _, rows = fetch(conn, q.sql, q.bind({"k": 1}))
    assert [row[0] for row in rows] == ["org/quantized"]
    _, rows = fetch(conn, q.sql, q.bind())
    assert [row[0] for row in rows] == ["org/quantized", "org/adapter"]
    assert fetch(conn, q.sql, q.bind({"task": "missing"}))[1] == []


def test_derivative_counts_include_each_parent_of_a_merge(workload):
    conn, _, query = workload
    q = query("q02_derivatives_per_base_model.sql")
    _, rows = fetch(conn, q.sql, q.bind())
    assert {row[0]: tuple(int(value) for value in row[1:]) for row in rows} == {
        "org/base": (2, 0, 1, 1, 0),
        "org/adapter": (1, 0, 0, 0, 1),
        "org/quantized": (1, 0, 0, 0, 1),
        "org/merge": (1, 1, 0, 0, 0),
        "org/finetune": (1, 0, 1, 0, 0),
    }


@pytest.mark.parametrize(
    "depth,expected",
    [
        (0, {"org/base": 0}),
        (1, {"org/base": 0, "org/adapter": 1, "org/quantized": 1}),
        (2, {"org/base": 0, "org/adapter": 1, "org/quantized": 1, "org/merge": 2}),
        (
            6,
            {
                "org/base": 0,
                "org/adapter": 1,
                "org/quantized": 1,
                "org/merge": 2,
                "org/finetune": 3,
            },
        ),
    ],
)
def test_family_depth_merge_and_cycle(workload, depth, expected):
    conn, _, query = workload
    q = query("q03_model_family_tree.sql")
    _, rows = fetch(conn, q.sql, q.bind({"model": "org/base", "max_depth": depth}))
    assert {row[1]: row[0] for row in rows} == expected
    assert len(rows) == len(expected)


def test_unknown_family_returns_no_rows(workload):
    conn, _, query = workload
    q = query("q03_model_family_tree.sql")
    assert fetch(conn, q.sql, q.bind({"model": "missing"}))[1] == []


def test_leaderboard_pages_are_stable_at_ties(workload):
    conn, _, query = workload
    q = query("q11_leaderboard_page.sql")
    _, first = fetch(conn, q.sql, q.bind({"offset": 0, "k": 2}))
    _, second = fetch(conn, q.sql, q.bind({"offset": 2, "k": 2}))
    assert [row[0] for row in first + second] == [
        "org/base",
        "org/quantized",
        "org/adapter",
        "org/merge",
    ]
    assert fetch(conn, q.sql, q.bind({"offset": 100}))[1] == []


def test_task_query_returns_the_same_rows_under_e2_indexes(workload):
    conn, tables, query = workload
    q = query("q01_top_models_for_task.sql")
    session = Session(lambda: conn, None)
    answers = []
    for number, columns in enumerate(
        (None, "task_id, created_at", "task_id, downloads_30d", "downloads_30d, task_id")
    ):
        indexes = (
            () if columns is None else (IndexDef(tables["model"], f"ix_e2_{number}", columns),)
        )
        with ExitStack() as undo:
            _apply_variant(undo, session, Variant(str(number), indexes=indexes))
            answers.append(fetch(conn, q.sql, q.bind({"k": 1}))[1])
    assert all(rows == answers[0] for rows in answers)
