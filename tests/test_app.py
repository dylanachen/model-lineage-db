"""Check the app's query, plan, and connection-error paths."""

import datetime as dt

import pymysql
import pytest

from modellineage.common.config import PROJECT_ROOT

AppTest = pytest.importorskip("streamlit.testing.v1").AppTest
APP = PROJECT_ROOT / "src/modellineage/app/streamlit_app.py"


def test_app_reports_an_unavailable_database(monkeypatch):
    def unavailable(*args, **kwargs):
        raise pymysql.OperationalError(2003, "service unavailable")

    monkeypatch.setattr("modellineage.common.db.open_connection", unavailable)
    app = AppTest.from_file(APP).run()
    assert not app.exception
    assert "Cannot connect" in app.error[0].value


def test_app_runs_queries_and_shows_plans(mysql_conn):
    app = AppTest.from_file(APP, default_timeout=20).run()
    assert not app.exception
    app.button[0].click().run()
    assert not app.exception and not app.error
    assert len(app.dataframe[0].value) == 20
    app.button[1].click().run()
    assert not app.exception and not app.error
    assert len(app.code) == 2
    app.text_input[0].set_value("missing-task").run()
    app.button[0].click().run()
    assert app.dataframe[0].value.empty
    app.sidebar.radio[0].set_value("Physical design").run()
    assert not app.exception and not app.error
    assert len(app.toggle) > 0


@pytest.mark.parametrize("query_name", ["q07_fastest_growing_models", "q08_top_models_in_week"])
def test_app_snapshot_queries_and_plans(mysql_conn, query_name):
    app = AppTest.from_file(APP, default_timeout=30).run()
    app.sidebar.radio[0].set_value(query_name).run()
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
    app.sidebar.radio[0].set_value(query_name).run()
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
    app.sidebar.radio[0].set_value("q10_model_name_search").run()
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
    app.sidebar.radio[0].set_value("q05_paper_model_reach").run()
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


def test_app_live_demo_index_comparisons(mysql_conn):
    from modellineage.app.demo import DEMO_SPEC, index_visibility, prepared_indexes
    from modellineage.experiments.runner import Session
    from modellineage.experiments.spec import load_spec

    original = index_visibility(mysql_conn)
    with prepared_indexes(Session(lambda: mysql_conn, None), load_spec(DEMO_SPEC)):
        app = AppTest.from_file(APP, default_timeout=30).run()
        for query, table, index in [
            ("q08_top_models_in_week", "model_snapshot", "ix_demo_snapshot_date_model"),
            ("q11_leaderboard_page", "model", "ix_demo_likes_dl"),
        ]:
            app.sidebar.radio[0].set_value(query).run()
            if query.startswith("q11"):
                app.number_input[0].set_value(0).run()
            app.button[0].click().run()
            assert not app.exception and not app.error
            expected = app.dataframe[0].value.copy()
            assert len(expected) == 20
            app.button[1].click().run()
            assert index in app.code[1].value
            app.sidebar.radio[0].set_value("Physical design").run()
            app.selectbox[0].set_value(table).run()
            toggle = next(t for t in app.toggle if index in t.label)
            toggle.set_value(False).run()
            app.sidebar.radio[0].set_value(query).run()
            app.button[0].click().run()
            assert not app.exception and not app.error
            assert app.dataframe[0].value.equals(expected)
            app.button[1].click().run()
            assert index not in app.code[1].value
    assert index_visibility(mysql_conn) == original
