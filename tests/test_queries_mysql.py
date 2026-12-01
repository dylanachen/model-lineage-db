"""Check workload answers on a small lineage graph and historical snapshots."""

import re
import uuid
from contextlib import ExitStack
from dataclasses import replace
from datetime import date

import pytest

from modellineage.common.config import SQL_DIR
from modellineage.common.db import fetch
from modellineage.common.sqlfiles import load_query
from modellineage.experiments.runner import Session, _apply_variant
from modellineage.experiments.spec import HistogramDef, IndexDef, IndexRef, Variant


@pytest.fixture
def workload(mysql_conn):
    prefix = f"test_query_{uuid.uuid4().hex[:8]}_"
    tables = {
        name: prefix + name
        for name in (
            "author",
            "task",
            "model",
            "dataset",
            "model_dataset",
            "paper",
            "model_paper",
            "model_lineage",
            "model_snapshot",
        )
    }
    try:
        for name, table in tables.items():
            fetch(mysql_conn, f"CREATE TABLE `{table}` LIKE `{name}`")
            # The demo may be running; keep its indexes out of the fixture baseline.
            indexes = fetch(mysql_conn, f"SHOW INDEX FROM `{table}`")[1]
            demo_indexes = {row[2] for row in indexes if row[2].startswith("ix_demo_")}
            for index in demo_indexes:
                fetch(mysql_conn, f"ALTER TABLE `{table}` DROP INDEX `{index}`")
        fetch(mysql_conn, f"INSERT INTO `{tables['author']}` VALUES (1, 'org')")
        fetch(
            mysql_conn,
            f"INSERT INTO `{tables['task']}` VALUES "
            "(1, 'text-generation'), (2, 'graph-ml'), (3, 'empty-task')",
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
            f"INSERT INTO `{tables['dataset']}` (dataset_id, hub_id, author_id, created_at) VALUES "
            "(1, 'org/dataset-one', 1, '2024-01-01'), (2, 'org/dataset-two', 1, '2024-01-01'), "
            "(3, 'org/dataset-three', 1, '2024-01-01'), (4, 'org/unlinked', 1, '2024-01-01')",
        )
        fetch(
            mysql_conn,
            f"INSERT INTO `{tables['model_dataset']}` VALUES "
            "(1, 1), (2, 1), (4, 1), (2, 2), (3, 2), (5, 3), (6, 3)",
        )
        fetch(
            mysql_conn,
            f"INSERT INTO `{tables['model_lineage']}` VALUES "
            "(2, 1), (3, 1), (4, 2), (4, 3), (5, 4), (2, 5)",
        )
        fetch(
            mysql_conn,
            f"INSERT INTO `{tables['model_snapshot']}` VALUES "
            "(1, '2026-08-26', 100, 0), (1, '2026-09-16', 250, 1), (1, '2026-09-23', 200, 1), "
            "(2, '2026-08-26', 0, 0), (2, '2026-09-16', 50, 3), (2, '2026-09-23', 100, 4), "
            "(3, '2026-08-26', 300, 8), (3, '2026-09-16', 240, 9), (3, '2026-09-23', 200, 9), "
            "(4, '2026-08-26', 0, 0), (4, '2026-09-23', 0, 0), "
            "(5, '2026-08-25', 1, 0), (5, '2026-09-23', 999, 2), "
            "(6, '2026-08-26', 10, 0), (6, '2026-09-22', 500, 1)",
        )

        def query(filename):
            query = load_query(SQL_DIR / "queries" / filename)
            sql = re.sub(
                rf"\b(FROM|JOIN)\s+({'|'.join(tables)})\b",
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


@pytest.fixture
def cited_papers(workload):
    conn, tables, _ = workload
    fetch(
        conn,
        f"INSERT INTO `{tables['paper']}` (arxiv_id, title) VALUES "
        "('2501.00001', 'Shared roots'), ('2501.00002', 'Single root'), "
        "('2501.00003', NULL), ('2501.00004', 'Uncited')",
    )
    fetch(
        conn,
        f"INSERT INTO `{tables['model_paper']}` VALUES "
        "(1, '2501.00001'), (3, '2501.00001'), (1, '2501.00002'), (6, '2501.00003')",
    )
    return workload


@pytest.mark.parametrize(
    "depth,expected",
    [
        (1, [("2501.00001", "Shared roots", 2, 2, 4), ("2501.00002", "Single root", 1, 2, 3)]),
        (2, [("2501.00001", "Shared roots", 2, 3, 5), ("2501.00002", "Single root", 1, 3, 4)]),
        (6, [("2501.00002", "Single root", 1, 4, 5), ("2501.00001", "Shared roots", 2, 3, 5)]),
        (64, [("2501.00002", "Single root", 1, 4, 5), ("2501.00001", "Shared roots", 2, 3, 5)]),
    ],
)
def test_paper_reach_deduplicates_citations_merges_and_cycles(cited_papers, depth, expected):
    conn, _, query = cited_papers
    q = query("q05_paper_model_reach.sql")
    rows = fetch(conn, q.sql, q.bind({"max_depth": depth}))[1]
    assert rows == expected + [("2501.00003", None, 1, 0, 1)]


def test_paper_reach_at_depth_zero_is_direct_citations(cited_papers):
    conn, _, query = cited_papers
    q = query("q05_paper_model_reach.sql")
    assert fetch(conn, q.sql, q.bind({"max_depth": 0}))[1] == [
        ("2501.00001", "Shared roots", 2, 0, 2),
        ("2501.00003", None, 1, 0, 1),
        ("2501.00002", "Single root", 1, 0, 1),
    ]


def test_paper_reach_limits_and_invalid_depth(cited_papers):
    conn, _, query = cited_papers
    q = query("q05_paper_model_reach.sql")
    assert fetch(conn, q.sql, q.bind({"k": 1}))[1] == [("2501.00001", "Shared roots", 2, 3, 5)]
    assert fetch(conn, q.sql, q.bind({"k": 0}))[1] == []
    assert fetch(conn, q.sql, q.bind({"max_depth": -1}))[1] == []


def test_paper_reach_without_lineage_is_direct_citations(cited_papers):
    conn, tables, query = cited_papers
    fetch(conn, f"DELETE FROM `{tables['model_lineage']}`")
    q = query("q05_paper_model_reach.sql")
    assert fetch(conn, q.sql, q.bind())[1] == [
        ("2501.00001", "Shared roots", 2, 0, 2),
        ("2501.00003", None, 1, 0, 1),
        ("2501.00002", "Single root", 1, 0, 1),
    ]


def test_paper_reach_without_citations_is_empty(cited_papers):
    conn, tables, query = cited_papers
    fetch(conn, f"DELETE FROM `{tables['model_paper']}`")
    q = query("q05_paper_model_reach.sql")
    assert fetch(conn, q.sql, q.bind())[1] == []


def test_datasets_count_models_within_the_selected_task(workload):
    conn, _, query = workload
    q = query("q04_datasets_for_task.sql")
    assert fetch(conn, q.sql, q.bind())[1] == [
        ("org/dataset-two", 2),
        ("org/dataset-one", 2),
        ("org/dataset-three", 1),
    ]
    assert fetch(conn, q.sql, q.bind({"k": 1}))[1] == [("org/dataset-two", 2)]
    assert fetch(conn, q.sql, q.bind({"task": "graph-ml"}))[1] == [("org/dataset-one", 1)]


@pytest.mark.parametrize("params", [{"task": "missing"}, {"task": "empty-task"}, {"k": 0}])
def test_dataset_ranking_can_be_empty(workload, params):
    conn, _, query = workload
    q = query("q04_datasets_for_task.sql")
    assert fetch(conn, q.sql, q.bind(params))[1] == []


def test_dataset_ranking_handles_an_empty_junction(workload):
    conn, tables, query = workload
    fetch(conn, f"DELETE FROM `{tables['model_dataset']}`")
    q = query("q04_datasets_for_task.sql")
    assert fetch(conn, q.sql, q.bind())[1] == []


@pytest.fixture
def author_rankings(workload):
    conn, tables, _ = workload
    fetch(
        conn,
        f"INSERT INTO `{tables['author']}` VALUES "
        "(2, 'other'), (3, 'zero'), (4, 'solo'), (5, 'without-models')",
    )
    fetch(
        conn,
        f"INSERT INTO `{tables['model']}` "
        "(model_id, hub_id, author_id, task_id, created_at, last_modified, downloads_30d) VALUES "
        "(7, 'other/one', 2, 1, '2025-01-01', '2025-01-01', 120), "
        "(8, 'other/two', 2, 1, '2025-01-01', '2025-01-01', 80), "
        "(9, 'other/graph', 2, 2, '2025-01-01', '2025-01-01', 5), "
        "(10, 'zero/text', 3, 1, '2025-01-01', '2025-01-01', 0), "
        "(11, 'zero/graph', 3, 2, '2025-01-01', '2025-01-01', 0), "
        "(12, 'solo/graph', 4, 2, '2025-01-01', '2025-01-01', 10)",
    )
    return workload


def test_authors_are_ranked_separately_for_each_task(author_rankings):
    conn, _, query = author_rankings
    q = query("q06_top_authors_per_task.sql")
    assert fetch(conn, q.sql, q.bind())[1] == [
        ("graph-ml", 1, "solo", 1, 10),
        ("graph-ml", 2, "org", 1, 10),
        ("graph-ml", 3, "other", 1, 5),
        ("graph-ml", 4, "zero", 1, 0),
        ("text-generation", 1, "other", 2, 200),
        ("text-generation", 2, "org", 4, 200),
        ("text-generation", 3, "zero", 1, 0),
    ]
    assert fetch(conn, q.sql, q.bind({"k": 1}))[1] == [
        ("graph-ml", 1, "solo", 1, 10),
        ("text-generation", 1, "other", 2, 200),
    ]


@pytest.mark.parametrize("k", [0, -1])
def test_author_ranking_without_requested_ranks_is_empty(author_rankings, k):
    conn, _, query = author_rankings
    q = query("q06_top_authors_per_task.sql")
    assert fetch(conn, q.sql, q.bind({"k": k}))[1] == []


def test_author_totals_exceed_a_single_unsigned_counter(author_rankings):
    conn, tables, query = author_rankings
    fetch(
        conn, f"UPDATE `{tables['model']}` SET downloads_30d = 4000000000 WHERE model_id IN (7, 8)"
    )
    q = query("q06_top_authors_per_task.sql")
    rows = fetch(conn, q.sql, q.bind({"k": 1}))[1]
    assert rows[-1] == ("text-generation", 1, "other", 2, 8000000000)


def test_author_ranking_handles_no_models(author_rankings):
    conn, tables, query = author_rankings
    fetch(conn, f"DELETE FROM `{tables['model']}`")
    q = query("q06_top_authors_per_task.sql")
    assert fetch(conn, q.sql, q.bind())[1] == []


@pytest.fixture
def quantizers(workload):
    conn, tables, _ = workload
    fetch(conn, f"INSERT INTO `{tables['author']}` VALUES (2, 'other'), (3, 'unresolved')")
    fetch(
        conn,
        f"INSERT INTO `{tables['model']}` "
        "(model_id, hub_id, author_id, derivation, created_at, last_modified) VALUES "
        "(7, 'org/quant-a', 1, 'quantized', '2025-01-01', '2025-01-01'), "
        "(8, 'org/quant-b', 1, 'quantized', '2025-01-01', '2025-01-01'), "
        "(9, 'other/quant', 2, 'quantized', '2025-01-01', '2025-01-01'), "
        "(10, 'other/finetune', 2, 'finetune', '2025-01-01', '2025-01-01'), "
        "(11, 'unresolved/quant', 3, 'quantized', '2025-01-01', '2025-01-01')",
    )
    fetch(
        conn,
        f"INSERT INTO `{tables['model_lineage']}` VALUES "
        "(7, 1), (8, 2), (8, 4), (9, 1), (9, 2), (9, 4), (10, 6)",
    )
    return workload


def test_quantizer_coverage_counts_distinct_parents_and_children(quantizers):
    conn, _, query = quantizers
    q = query("q09_quantizer_coverage.sql")
    assert fetch(conn, q.sql, q.bind())[1] == [("other", 3, 1), ("org", 3, 3)]
    assert fetch(conn, q.sql, q.bind({"k": 1}))[1] == [("other", 3, 1)]
    assert fetch(conn, q.sql, q.bind({"k": 0}))[1] == []


@pytest.mark.parametrize("empty", ["lineage", "quantizations"])
def test_quantizer_ranking_handles_no_qualifying_links(quantizers, empty):
    conn, tables, query = quantizers
    if empty == "lineage":
        fetch(conn, f"DELETE FROM `{tables['model_lineage']}`")
    else:
        fetch(conn, f"UPDATE `{tables['model']}` SET derivation = NULL")
    q = query("q09_quantizer_coverage.sql")
    assert fetch(conn, q.sql, q.bind())[1] == []


@pytest.fixture
def search_models(workload):
    conn, tables, _ = workload
    names = [
        "org/Llama_100%",
        "org/llama_100%",
        "org/LlamaX100-any",
        "org/say'hi",
        "org/back\\slash",
        "org/wow!_100%",
        "org/模型",
        'org/say"hi',
        "org/end!",
        "org/percent%_!",
    ]
    with conn.cursor() as cursor:
        cursor.executemany(
            f"INSERT INTO `{tables['model']}` "
            "(model_id, hub_id, author_id, created_at, last_modified, downloads_30d) "
            "VALUES (%s, %s, 1, '2025-01-01', '2025-01-01', 20)",
            list(enumerate(names, 7)),
        )
    return workload


@pytest.mark.parametrize(
    "fragment,expected",
    [
        ("Llama", ["org/LlamaX100-any", "org/Llama_100%"]),
        ("llama", ["org/llama_100%"]),
        ("%", ["org/percent%_!", "org/wow!_100%", "org/llama_100%", "org/Llama_100%"]),
        ("_", ["org/percent%_!", "org/wow!_100%", "org/llama_100%", "org/Llama_100%"]),
        ("!", ["org/percent%_!", "org/end!", "org/wow!_100%"]),
        ("%_!", ["org/percent%_!"]),
        ("!_", ["org/wow!_100%"]),
        ("\\", ["org/back\\slash"]),
        ("'", ["org/say'hi"]),
        ('"', ['org/say"hi']),
        ("模型", ["org/模型"]),
        ("Llama_100%", ["org/Llama_100%"]),
        ("x' OR 1=1 --", []),
        ("missing", []),
        (" ", []),
        ("", []),
    ],
)
def test_model_search_is_literal_and_case_sensitive(search_models, fragment, expected):
    conn, _, query = search_models
    q = query("q10_model_name_search.sql")
    rows = fetch(conn, q.sql, q.bind({"fragment": fragment}))[1]
    assert rows == [(name, 20, 0) for name in expected]


def test_model_search_applies_limits_after_stable_ranking(search_models):
    conn, _, query = search_models
    q = query("q10_model_name_search.sql")
    assert fetch(conn, q.sql, q.bind({"fragment": "Llama", "k": 1}))[1] == [
        ("org/LlamaX100-any", 20, 0)
    ]
    assert fetch(conn, q.sql, q.bind({"fragment": "Llama", "k": 0}))[1] == []


def test_model_search_handles_an_empty_catalog(search_models):
    conn, tables, query = search_models
    fetch(conn, f"DELETE FROM `{tables['model']}`")
    q = query("q10_model_name_search.sql")
    assert fetch(conn, q.sql, q.bind())[1] == []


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


@pytest.mark.parametrize(
    "filename,params",
    [
        ("q02_derivatives_per_base_model.sql", {}),
        ("q03_model_family_tree.sql", {"model": "org/base", "max_depth": 2}),
        ("q03_model_family_tree.sql", {"model": "org/base", "max_depth": 6}),
    ],
)
def test_lineage_answers_match_with_parent_index_hidden(workload, filename, params):
    conn, tables, query = workload
    q = query(filename)
    expected = fetch(conn, q.sql, q.bind(params))[1]
    variant = Variant("hidden", invisible=(IndexRef(tables["model_lineage"], "fk_ml_parent"),))
    with ExitStack() as undo:
        _apply_variant(undo, Session(lambda: conn, None), variant)
        assert fetch(conn, q.sql, q.bind(params))[1] == expected


@pytest.mark.parametrize("visible,buckets", [(True, 0), (False, 0), (False, 64)])
def test_selectivity_filters_return_the_same_counts_across_variants(workload, visible, buckets):
    conn, tables, query = workload
    variant = Variant(
        "selectivity",
        invisible=() if visible else (IndexRef(tables["model"], "fk_model_task"),),
        histograms=(HistogramDef(tables["model"], "task_id", buckets),),
    )
    task_query = query(SQL_DIR / "experiments/e1_task_filter.sql")
    unassigned_query = query(SQL_DIR / "experiments/e1_unassigned_filter.sql")
    with ExitStack() as undo:
        _apply_variant(undo, Session(lambda: conn, None), variant)
        assert fetch(conn, task_query.sql, task_query.bind())[1] == [(4, 200)]
        assert fetch(conn, task_query.sql, task_query.bind({"task": "graph-ml"}))[1] == [(1, 10)]
        assert fetch(conn, task_query.sql, task_query.bind({"task": "missing"}))[1] == [(0, None)]
        assert fetch(conn, unassigned_query.sql, unassigned_query.bind())[1] == [(1, 5)]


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


@pytest.mark.parametrize(
    "sort_buffer,indexed", [(32768, False), (262144, False), (16777216, False), (262144, True)]
)
def test_leaderboard_pages_match_under_e5_designs(workload, sort_buffer, indexed):
    conn, tables, query = workload
    q = query("q11_leaderboard_page.sql")
    indexes = (
        (IndexDef(tables["model"], "ix_test_e5_likes_dl", "likes, downloads_all_time"),)
        if indexed
        else ()
    )
    original = fetch(conn, "SELECT @@SESSION.sort_buffer_size")[1][0][0]
    with ExitStack() as undo:
        _apply_variant(undo, Session(lambda: conn, None), Variant("leaderboard", indexes=indexes))
        undo.callback(fetch, conn, "SET SESSION sort_buffer_size = %s", (original,))
        fetch(conn, "SET SESSION sort_buffer_size = %s", (sort_buffer,))
        for offset, names in [
            (0, ["org/base", "org/quantized"]),
            (2, ["org/adapter", "org/merge"]),
            (6, []),
        ]:
            rows = fetch(conn, q.sql, q.bind({"offset": offset, "k": 2}))[1]
            assert [row[0] for row in rows] == names
        assert fetch(conn, q.sql, q.bind({"offset": 0, "k": 0}))[1] == []
    assert fetch(conn, "SELECT @@SESSION.sort_buffer_size")[1][0][0] == original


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


def test_growth_uses_exact_endpoints_and_absolute_increases(workload):
    conn, _, query = workload
    q = query("q07_fastest_growing_models.sql")
    _, rows = fetch(conn, q.sql, q.bind())
    assert rows == [
        ("org/adapter", date(2026, 8, 26), date(2026, 9, 23), 0, 100, 100),
        ("org/base", date(2026, 8, 26), date(2026, 9, 23), 100, 200, 100),
    ]
    assert fetch(conn, q.sql, q.bind({"k": 1}))[1] == rows[:1]


def test_growth_respects_the_week_interval(workload):
    conn, _, query = workload
    q = query("q07_fastest_growing_models.sql")
    _, rows = fetch(conn, q.sql, q.bind({"weeks": 1}))
    assert rows == [("org/adapter", date(2026, 9, 16), date(2026, 9, 23), 50, 100, 50)]


def test_growth_supports_large_unsigned_counters(workload):
    conn, tables, query = workload
    fetch(
        conn,
        f"UPDATE `{tables['model_snapshot']}` SET downloads_30d = "
        "CASE snapshot_date WHEN '2026-08-26' THEN 3000000000 ELSE 4000000000 END "
        "WHERE model_id = 2 AND snapshot_date IN ('2026-08-26', '2026-09-23')",
    )
    q = query("q07_fastest_growing_models.sql")
    _, rows = fetch(conn, q.sql, q.bind({"k": 1}))
    assert rows == [
        ("org/adapter", date(2026, 8, 26), date(2026, 9, 23), 3000000000, 4000000000, 1000000000)
    ]


@pytest.mark.parametrize(
    "params",
    [{"as_of": "2026-09-22"}, {"as_of": "2026-09-24"}, {"weeks": 0}, {"weeks": -1}, {"k": 0}],
)
def test_growth_without_a_valid_comparison_returns_no_rows(workload, params):
    conn, _, query = workload
    q = query("q07_fastest_growing_models.sql")
    assert fetch(conn, q.sql, q.bind(params))[1] == []


def test_historical_leaderboard_uses_snapshot_metrics_and_breaks_ties(workload):
    conn, _, query = workload
    q = query("q08_top_models_in_week.sql")
    _, rows = fetch(conn, q.sql, q.bind())
    end = date(2026, 9, 23)
    assert rows == [
        ("org/finetune", end, 999, 2),
        ("org/quantized", end, 200, 9),
        ("org/base", end, 200, 1),
        ("org/adapter", end, 100, 4),
        ("org/merge", end, 0, 0),
    ]
    assert fetch(conn, q.sql, q.bind({"k": 2}))[1] == rows[:2]


def test_historical_leaderboard_accepts_another_date(workload):
    conn, _, query = workload
    q = query("q08_top_models_in_week.sql")
    assert fetch(conn, q.sql, q.bind({"snapshot_date": "2026-09-22"}))[1] == [
        ("org/isolated", date(2026, 9, 22), 500, 1)
    ]


@pytest.mark.parametrize("params", [{"snapshot_date": "2026-09-24"}, {"k": 0}])
def test_historical_leaderboard_can_be_empty(workload, params):
    conn, _, query = workload
    q = query("q08_top_models_in_week.sql")
    assert fetch(conn, q.sql, q.bind(params))[1] == []


@pytest.mark.parametrize(
    "filename", ["q07_fastest_growing_models.sql", "q08_top_models_in_week.sql"]
)
def test_snapshot_queries_handle_empty_history(workload, filename):
    conn, tables, query = workload
    fetch(conn, f"DELETE FROM `{tables['model_snapshot']}`")
    q = query(filename)
    assert fetch(conn, q.sql, q.bind())[1] == []


@pytest.mark.parametrize(
    "filename", ["q07_fastest_growing_models.sql", "q08_top_models_in_week.sql"]
)
def test_snapshot_results_match_with_a_date_first_index(workload, filename):
    conn, tables, query = workload
    q = query(filename)
    baseline = fetch(conn, q.sql, q.bind())[1]
    index = IndexDef(tables["model_snapshot"], "ix_date_model", "snapshot_date, model_id")
    session = Session(lambda: conn, None)
    with ExitStack() as undo:
        runner_variant = Variant("date first", indexes=(index,))
        _apply_variant(undo, session, runner_variant)
        assert fetch(conn, q.sql, q.bind())[1] == baseline
    indexes = fetch(conn, f"SHOW INDEX FROM `{tables['model_snapshot']}`")[1]
    assert {row[2] for row in indexes} == {"PRIMARY"}
