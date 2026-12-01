"""Check the app's query, plan, and connection-error paths."""

import datetime as dt
from unittest.mock import patch

import pymysql
import pytest

from modellineage.common.config import PROJECT_ROOT

AppTest = pytest.importorskip("streamlit.testing.v1").AppTest
APP = PROJECT_ROOT / "src/modellineage/app/streamlit_app.py"


def visit(app, url_path):
    # AppTest.switch_page accepts file paths, but this app uses callable pages.
    import streamlit as st

    with patch("streamlit.navigation", wraps=st.navigation) as navigation:
        app.run()
    registered = navigation.call_args.args[0]
    page = next(p for p in registered if p.url_path == url_path)
    app._page_hash = page._script_hash
    return app.run()


def test_app_reports_an_unavailable_database(monkeypatch):
    def unavailable(*args, **kwargs):
        raise pymysql.OperationalError(2003, "service unavailable")

    monkeypatch.setattr("modellineage.common.db.open_connection", unavailable)
    app = AppTest.from_file(APP).run()
    assert not app.exception
    assert not app.error
    visit(app, "indexes")
    assert not app.error
    visit(app, "q01_top_models_for_task")
    app.button[0].click().run()
    assert "Database error" in app.error[0].value


def test_app_runs_queries_and_shows_plans(mysql_conn):
    app = AppTest.from_file(APP, default_timeout=20).run()
    assert not app.exception
    visit(app, "q01_top_models_for_task")
    app.button[0].click().run()
    assert not app.exception and not app.error
    assert len(app.dataframe[0].value) == 20
    assert [h.value for h in app.subheader] == [
        "Inputs",
        "Results",
        "Query Structure",
        "SQL",
        "Execution Plan",
    ]
    assert not app.expander
    expected = app.dataframe[0].value.copy()
    app.button[1].click().run()
    assert not app.exception and not app.error
    assert len(app.code) == 2
    assert app.dataframe[0].value.equals(expected)
    app.selectbox[0].set_value("Measured Plan").run()
    assert len(app.code) == 1
    app.button[1].click().run()
    assert "actual time=" in app.code[1].value
    assert app.dataframe[0].value.equals(expected)
    visit(app, "indexes")
    visit(app, "q01_top_models_for_task")
    assert app.dataframe[0].value.equals(expected)
    assert app.selectbox[0].value == "Measured Plan"
    assert "actual time=" in app.code[1].value
    app.text_input[0].set_value("missing-task").run()
    assert not app.dataframe
    assert len(app.code) == 1
    app.button[0].click().run()
    assert app.dataframe[0].value.empty
    visit(app, "indexes")
    assert not app.exception and not app.error
    assert not app.toggle
    assert app.button[0].label == "Run Live Comparison"


@pytest.mark.parametrize("query_name", ["q07_fastest_growing_models", "q08_top_models_in_week"])
def test_app_snapshot_queries_and_plans(mysql_conn, query_name):
    app = AppTest.from_file(APP, default_timeout=30).run()
    visit(app, query_name)
    assert not app.exception and not app.error
    assert app.date_input[0].value == dt.date(2026, 9, 23)
    if query_name.startswith("q07"):
        assert app.number_input[0].value == 4
        assert app.number_input[0].min == 1
    app.button[0].click().run()
    assert not app.exception and not app.error
    assert len(app.dataframe[0].value) == 20
    app.button[1].click().run()
    assert not app.exception and not app.error
    assert len(app.code) == 2
    app.date_input[0].set_value(dt.date(2026, 9, 24)).run()
    app.button[0].click().run()
    assert not app.exception and not app.error
    assert app.dataframe[0].value.empty


@pytest.mark.parametrize(
    "query_name", ["q04_datasets_for_task", "q06_top_authors_per_task", "q09_quantizer_coverage"]
)
def test_app_aggregate_queries_and_plans(mysql_conn, query_name):
    app = AppTest.from_file(APP, default_timeout=45).run()
    visit(app, query_name)
    app.button[0].click().run()
    assert not app.exception and not app.error
    rows = app.dataframe[0].value
    assert not rows.empty
    if query_name.startswith("q04"):
        assert len(rows) == 20
    elif query_name.startswith("q06"):
        assert (rows["task_rank"] <= 5).all()
        assert rows.groupby("task").size().max() <= 5
    else:
        assert len(rows) == 20
        assert rows["base_models"].is_monotonic_decreasing
    app.button[1].click().run()
    assert not app.exception and not app.error
    assert len(app.code) == 2
    app.number_input[0].set_value(0).run()
    app.button[0].click().run()
    assert not app.exception and not app.error
    assert app.dataframe[0].value.empty


def test_app_literal_name_search_and_plan(mysql_conn):
    app = AppTest.from_file(APP, default_timeout=30).run()
    visit(app, "q10_model_name_search")
    assert app.text_input[0].value == "Llama-3.1"
    app.button[0].click().run()
    assert not app.exception and not app.error
    rows = app.dataframe[0].value
    assert len(rows) == 20
    assert rows["hub_id"].str.contains("Llama-3.1", regex=False).all()
    assert rows["downloads_30d"].is_monotonic_decreasing
    app.button[1].click().run()
    assert not app.exception and not app.error
    assert len(app.code) == 2
    for fragment in ["%", ""]:
        app.text_input[0].set_value(fragment).run()
        app.button[0].click().run()
        assert not app.exception and not app.error
        assert app.dataframe[0].value.empty


def test_app_paper_reach_and_plan(mysql_conn):
    app = AppTest.from_file(APP, default_timeout=60).run()
    visit(app, "q05_paper_model_reach")
    assert app.number_input[0].value == 2
    assert app.number_input[0].min == 0
    assert app.number_input[0].max == 64
    app.button[0].click().run()
    assert not app.exception and not app.error
    rows = app.dataframe[0].value
    assert len(rows) == 20
    assert rows["total_models"].is_monotonic_decreasing
    assert (rows["direct_models"] + rows["downstream_models"] == rows["total_models"]).all()
    app.button[1].click().run()
    assert not app.exception and not app.error
    assert len(app.code) == 2
    app.number_input[0].set_value(0).run()
    app.button[0].click().run()
    assert not app.exception and not app.error
    assert (app.dataframe[0].value["downstream_models"] == 0).all()
    app.number_input[1].set_value(0).run()
    app.button[0].click().run()
    assert not app.exception and not app.error
    assert app.dataframe[0].value.empty


def test_app_recorded_comparisons_cover_all_scenarios():
    from modellineage.app.comparisons import EXPERIMENTS

    app = AppTest.from_file(APP, default_timeout=20).run()
    visit(app, "indexes")
    for experiment in EXPERIMENTS:
        app.selectbox[0].set_value(experiment.title).run()
        for condition in experiment.spec.conditions:
            if len(experiment.spec.conditions) > 1:
                app.selectbox[1].set_value(condition.label.title()).run()
            else:
                assert [box.label for box in app.selectbox] == ["Experiment", "Plan Type"]
            assert not app.exception and not app.error
            assert len(app.dataframe[0].value) == len(experiment.spec.variants)
            charts = app.get("vega_lite_chart") or app.get("arrow_vega_lite_chart")
            assert len(charts) == 1
            assert [button.label for button in app.button] == ["Run Live Comparison"]
            assert [heading.value for heading in app.subheader][-3:] == [
                "SQL",
                "Designs Compared",
                "Execution Plans",
            ]
            assert [item.label for item in app.expander] == ["Run Details"]
            app.selectbox[-1].set_value("Measured Plan").run()
            assert app.code[0].value == experiment.spec.query.sql
            assert all("actual time=" in code.value for code in app.code[1:])


def test_failed_live_comparison_keeps_the_previous_result(monkeypatch):
    from dataclasses import replace
    from unittest.mock import Mock

    from modellineage.app import comparison_page
    from modellineage.app.comparisons import EXPERIMENTS, recorded_comparison

    experiment = EXPERIMENTS[0]
    saved = recorded_comparison(experiment, experiment.spec.conditions[0])
    live = replace(saved, source="Live Run · Test Fixture", verified=True)
    monkeypatch.setattr(
        comparison_page,
        "live_comparison",
        Mock(side_effect=[live, RuntimeError("Comparison interrupted")]),
    )
    app = AppTest.from_file(APP).run()
    visit(app, "indexes")
    assert [button.label for button in app.button] == ["Run Live Comparison"]
    app.button[0].click().run()
    assert not app.error and not app.exception
    assert [button.label for button in app.button] == ["Run Live Comparison", "Show Recorded Run"]
    key = "comparison.result.e1_task_selectivity.common task"
    app.button[0].click().run()
    assert [error.value for error in app.error] == ["Comparison interrupted"]
    assert app.session_state[key] == live
    assert any(caption.value == live.source for caption in app.caption)
    app.button[1].click().run()
    assert not app.error and not app.exception
    assert key not in app.session_state
    assert [button.label for button in app.button] == ["Run Live Comparison"]


def test_app_live_comparison_and_cached_results(mysql_conn):
    app = AppTest.from_file(APP, default_timeout=120).run()
    visit(app, "indexes")
    app.selectbox[1].set_value("Rare Task").run()
    app.button[0].click().run()
    assert not app.exception and not app.error, [e.value for e in app.error]
    key = "comparison.result.e1_task_selectivity.rare task"
    result = app.session_state[key]
    assert result.verified
    app.selectbox[2].set_value("Measured Plan").run()
    assert app.session_state[key].designs[0].timings == result.designs[0].timings
    visit(app, "q01_top_models_for_task")
    visit(app, "indexes")
    assert app.selectbox[1].value == "Rare Task"
    assert app.session_state[key].verified
    app.button[1].click().run()
    assert key not in app.session_state


def test_app_overview_explains_the_demo(mysql_conn):
    from modellineage.app.catalog import QUERY_PAGES

    app = AppTest.from_file(APP).run()
    assert not app.exception and not app.error
    assert app.title[0].value == "Model Lineage Explorer"
    assert [h.value for h in app.subheader][:1] == ["Start Exploring"]
    links = app.main.get("page_link")
    assert len(links) == 15
    assert {link.proto.label for link in links[3:]} == {
        f"Q{int(name[1:3])} · {title}"
        for queries in QUERY_PAGES.values()
        for name, title, _ in queries
    } | {"Tool · Index Comparisons"}
    assert not app.expander
    assert "Query Map" in [h.value for h in app.subheader]
    assert len(app.sidebar.get("page_link")) == 14
    assert [link.proto.label for link in app.sidebar.get("page_link")][:2] == [
        "Overview",
        "How It Works",
    ]
    assert not app.sidebar.radio
    assert not app.button


def test_app_model_family_explains_generations(mysql_conn):
    app = AppTest.from_file(APP, default_timeout=30).run()
    visit(app, "q03_model_family_tree")
    assert app.title[0].value == "Model Families"
    app.text_input[0].set_value("google/bert_uncased_L-2_H-128_A-2").run()
    app.number_input[0].set_value(2).run()
    app.button[0].click().run()
    assert not app.exception and not app.error
    assert len(app.dataframe[0].value) == 144
    assert app.dataframe[0].value["generation"].min() == 0
    assert app.dataframe[0].value["generation"].max() == 2


def test_app_how_it_works_matches_the_workload(mysql_conn):
    import json

    import streamlit as st

    from modellineage.common.config import SQL_DIR
    from modellineage.common.sqlfiles import load_queries

    with patch("streamlit.navigation", wraps=st.navigation) as navigation:
        app = AppTest.from_file(APP).run()
    registered = navigation.call_args.args[0]
    assert navigation.call_args.kwargs["position"] == "hidden"
    assert registered[1].title == "How It Works"
    assert all(p.title != "About the Demo" for p in registered)
    workload = load_queries(SQL_DIR / "queries")
    assert {q.name for q in workload} <= {p.url_path for p in registered}

    visit(app, "how_it_works")
    assert not app.exception and not app.error
    assert app.title[0].value == "How It Works"
    example = next(q for q in workload if q.name == "q08_top_models_in_week")
    assert app.code[0].value == example.sql
    assert json.loads(app.get("json")[0].value) == {"snapshot_date": "2026-09-23", "k": 20}
    assert {"From Data to Results", "Reading a Plan", "What the Timings Mean"} <= {
        h.value for h in app.subheader
    }
    assert not app.button and not app.dataframe


def test_app_query_profiles_match_the_sql_catalog(mysql_conn):
    from modellineage.app.catalog import QUERY_PAGES, QUERY_PROFILES
    from modellineage.common.config import SQL_DIR
    from modellineage.common.sqlfiles import load_queries

    names = {q.name for q in load_queries(SQL_DIR / "queries")}
    assert set(QUERY_PROFILES) == names
    assert {name for pages in QUERY_PAGES.values() for name, _, _ in pages} == names
    fields = ["Query Type", "Filters", "Joins", "Aggregation", "Advanced SQL", "Ordering and Limit"]
    app = AppTest.from_file(APP).run()
    for name in sorted(names):
        visit(app, name)
        assert not app.exception and not app.error
        profile = app.table[0].value
        assert list(profile["Property"]) == fields
        assert profile["Description"].str.len().gt(0).all()
        assert not app.dataframe
