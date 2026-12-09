"""Check full experiment coverage, recorded evidence, answer checks, and restoration."""

import json
import shutil
from unittest.mock import Mock

import pytest

from modellineage.app import comparisons
from modellineage.app.comparisons import EXPERIMENTS, CheckedSession, recorded_comparison
from modellineage.common.db import fetch, scalar
from modellineage.experiments.runner import Session


def test_recorded_comparisons_cover_every_spec_condition_and_variant():
    cells = 0
    conditions = 0
    for experiment in EXPERIMENTS:
        spec = experiment.spec
        for condition in spec.conditions:
            result = recorded_comparison(experiment, condition)
            assert [design.label for design in result.designs] == [v.label for v in spec.variants]
            assert len({d.summary["rows_returned"] for d in result.designs}) == 1
            for design in result.designs:
                assert design.summary["min_ms"] <= design.summary["median_ms"]
                assert design.summary["median_ms"] <= design.summary["max_ms"]
                assert "actual time=" in design.analyze
                assert design.tree and design.plan
                if design.timings:
                    assert len(design.timings["measured_ms"]) == spec.repetitions
            assert not result.verified
            conditions += 1
            cells += len(result.designs)
    assert conditions == 15
    assert cells == 41


@pytest.mark.parametrize("change", ["spacing", "settings", "sql"])
def test_recorded_comparison_checks_content_not_padding(tmp_path, monkeypatch, change):
    experiment = EXPERIMENTS[2]
    spec = experiment.spec
    directory = tmp_path / "results" / experiment.name / experiment.recorded_run
    shutil.copytree(
        comparisons.EXPERIMENTS_DIR / "results" / experiment.name / experiment.recorded_run,
        directory,
    )
    spec_path = tmp_path / "specs" / spec.path.name
    spec_path.parent.mkdir()
    text = "# Local formatting\n" + spec.path.read_text().replace("repetitions =", "repetitions  =")
    if change == "settings":
        text = text.replace("repetitions  = 7", "repetitions  = 8")
    elif change == "sql":
        path = directory / "environment.json"
        environment = json.loads(path.read_text())
        environment["query"] = environment["query"].replace("LIMIT %(k)s", "LIMIT 1")
        path.write_text(json.dumps(environment))
    spec_path.write_text(text)
    monkeypatch.setattr(comparisons, "EXPERIMENTS_DIR", tmp_path)
    if change == "spacing":
        assert len(recorded_comparison(experiment, spec.conditions[0]).designs) == 4
    else:
        with pytest.raises(ValueError, match="differs"):
            recorded_comparison(experiment, spec.conditions[0])


@pytest.mark.parametrize(
    ("original", "current", "equal"),
    [
        ("SELECT x  FROM t", "SELECT x FROM t", True),
        ("SELECT 'a  b',  x", "SELECT 'a  b', x", True),
        ("SELECT 'a  b'", "SELECT 'a b'", False),
        ("SELECT `a  b`", "SELECT `a b`", False),
        ("SELECT 'it''s  here'", "SELECT 'it''s here'", False),
        ("SELECT a b", "SELECT ab", False),
    ],
)
def test_sql_spacing_preserves_values_and_word_boundaries(original, current, equal):
    assert (comparisons._sql_spacing(original) == comparisons._sql_spacing(current)) == equal


@pytest.mark.parametrize("change", ["columns", "order", "value", "count"])
def test_checked_session_rejects_different_answers(monkeypatch, change):
    answer = (["id"], [(2,), (1,)])
    changed = {
        "columns": (["other"], answer[1]),
        "order": (answer[0], [(1,), (2,)]),
        "value": (answer[0], [(3,), (1,)]),
        "count": (answer[0], [(2,)]),
    }[change]
    session = CheckedSession.__new__(CheckedSession)
    session.conn = object()
    session.answer = None
    monkeypatch.setattr(comparisons, "fetch", Mock(side_effect=[answer, changed]))
    session.timed_run("SELECT", {})
    with pytest.raises(RuntimeError, match="results changed"):
        session.timed_run("SELECT", {})


def test_checked_session_accepts_empty_answers(monkeypatch):
    session = CheckedSession.__new__(CheckedSession)
    session.conn = object()
    session.answer = None
    monkeypatch.setattr(comparisons, "fetch", Mock(return_value=(["id"], [])))
    assert session.timed_run("SELECT", {})[1] == 0
    assert session.timed_run("SELECT", {})[1] == 0


def test_busy_comparison_does_not_change_database(monkeypatch):
    execute = Mock(return_value=0)
    monkeypatch.setattr(comparisons, "scalar", execute)
    with (
        pytest.raises(RuntimeError, match="Another comparison"),
        comparisons.comparison_baseline(Mock()),
    ):
        pytest.fail("busy lock must prevent entry")
    assert execute.call_count == 1


def database_state(conn):
    indexes = fetch(
        conn,
        "SELECT table_name, index_name, column_name, seq_in_index, "
        "non_unique, is_visible FROM information_schema.statistics "
        "WHERE table_schema = DATABASE() ORDER BY table_name, index_name, seq_in_index",
    )[1]
    histograms = fetch(
        conn,
        "SELECT TABLE_NAME, COLUMN_NAME, HISTOGRAM FROM "
        "information_schema.column_statistics WHERE SCHEMA_NAME = DATABASE()",
    )[1]
    return indexes, histograms


@pytest.mark.parametrize("fail", [False, True])
def test_live_comparison_restores_state_and_releases_lock(mysql_conn, monkeypatch, fail):
    from modellineage.common.config import load_settings
    from modellineage.common.db import open_connection

    experiment = EXPERIMENTS[0]
    condition = experiment.spec.conditions[1]
    before = database_state(mysql_conn)
    if before[1]:
        pytest.skip("this check expects the project baseline without histograms")
    sessions = []

    class TrackingSession(CheckedSession):
        def close(self):
            sessions.append(scalar(self.conn, "SELECT @@SESSION.sort_buffer_size"))
            super().close()

    monkeypatch.setattr(comparisons, "CheckedSession", TrackingSession)
    if fail:
        original = comparisons._run_cell

        def fail_histogram(session, spec, variant, condition, directory):
            if variant.histograms[0].buckets:
                raise RuntimeError("test interruption after histogram setup")
            return original(session, spec, variant, condition, directory)

        monkeypatch.setattr(comparisons, "_run_cell", fail_histogram)
        with pytest.raises(RuntimeError, match="test interruption"):
            comparisons.live_comparison(
                experiment, condition, lambda: open_connection(load_settings().mysql)
            )
    else:
        result = comparisons.live_comparison(
            experiment, condition, lambda: open_connection(load_settings().mysql)
        )
        assert result.verified and result.rows[0][0] == 202
        assert len(result.designs) == 3
        assert all(len(d.timings["measured_ms"]) == 7 for d in result.designs)
    assert database_state(mysql_conn) == before
    assert sessions == [scalar(mysql_conn, "SELECT @@SESSION.sort_buffer_size")]
    assert scalar(mysql_conn, "SELECT IS_FREE_LOCK(%s)", (comparisons.LOCK_NAME,)) == 1


def test_baseline_restores_existing_histogram_on_failure(mysql_conn):
    import json
    from contextlib import ExitStack

    from modellineage.experiments.runner import _apply_variant, _histogram
    from modellineage.experiments.spec import HistogramDef, Variant

    session = Session(lambda: mysql_conn, None)
    histogram = HistogramDef("model", "task_id", 64)
    with ExitStack() as undo:
        _apply_variant(undo, session, Variant("test histogram", histograms=(histogram,)))
        before = json.loads(_histogram(mysql_conn, histogram))
        with (
            pytest.raises(RuntimeError, match="interrupted"),
            comparisons.comparison_baseline(session),
        ):
            assert _histogram(mysql_conn, histogram) is None
            raise RuntimeError("interrupted")
        after = json.loads(_histogram(mysql_conn, histogram))
        before.pop("last-updated")
        after.pop("last-updated")
        before_buckets = before.pop("buckets")
        after_buckets = after.pop("buckets")
        assert before == after
        assert len(before_buckets) == len(after_buckets)
        for expected, restored in zip(before_buckets, after_buckets, strict=True):
            assert restored[0] == expected[0]
            # Importing JSON can round a cumulative probability by one binary digit.
            assert restored[1:] == pytest.approx(expected[1:], rel=0, abs=1e-15)
