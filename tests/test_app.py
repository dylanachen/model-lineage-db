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
