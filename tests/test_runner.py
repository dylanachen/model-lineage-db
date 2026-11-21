"""Regression checks for experiment timing and restoration of the baseline indexes."""

import json
from contextlib import ExitStack
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from modellineage.common.sqlfiles import parse_query
from modellineage.experiments import runner
from modellineage.experiments.spec import (
    Condition,
    ExperimentSpec,
    IndexDef,
    Variant,
)


@pytest.mark.parametrize("warmup,repetitions", [(0, 1), (0, 3), (1, 3), (3, 2)])
def test_cell_runs_exact_warmup_and_measured_counts(monkeypatch, tmp_path, warmup, repetitions):
    session = Mock()
    session.timed_run.return_value = (10.0, 2)
    session.counted_run.return_value = (20.0, 2, {"Sort_rows": 2})
    session.text.return_value = "plan"
    monkeypatch.setattr(runner, "_set_session", Mock())
    variant, condition = Variant("baseline"), Condition("default")
    spec = ExperimentSpec(
        name="timing",
        title="Timing",
        query=parse_query("SELECT 1"),
        variants=(variant,),
        conditions=(condition,),
        warmup=warmup,
        repetitions=repetitions,
    )

    result = runner._run_cell(session, spec, variant, condition, tmp_path)

    assert session.timed_run.call_count == warmup + repetitions - 1
    session.counted_run.assert_called_once_with("SELECT 1", {})
    assert result["first_run_ms"] == (10.0 if warmup else 20.0)
    assert result["rows_returned"] == 2
    assert result["Sort_rows"] == 2
    assert result["median_ms"] == {1: 20.0, 2: 15.0, 3: 10.0}[repetitions]
    runs = [c[0] for c in session.method_calls if c[0] in {"timed_run", "counted_run"}]
    assert runs[warmup] == "counted_run"
    assert len(list(tmp_path.iterdir())) == 4
    timings = json.loads((tmp_path / "baseline__default.timings.json").read_text())
    assert timings["warmup_ms"] == [10.0] * warmup
    assert timings["measured_ms"] == [20.0] + [10.0] * (repetitions - 1)
    assert timings["rows_returned"] == 2
    assert timings["params"] == {}


def test_partial_creation_restores_the_fk_index_before_dropping_the_covering_index(monkeypatch):
    first = IndexDef("model", "ix_task_date", "task_id, created_at")
    second = IndexDef("model", "ix_invalid", "missing_column")
    original = {"fk_model_task": ("task_id",)}
    covered = {first.name: ("task_id", "created_at")}
    monkeypatch.setattr(runner, "_index_columns", Mock(side_effect=[original, covered, covered]))
    statements = []

    def execute(conn, sql):
        statements.append(sql)
        if sql == second.create_sql:
            raise RuntimeError("index creation failed")
        return [], []

    monkeypatch.setattr(runner, "fetch", execute)
    variant = Variant("partial", indexes=(first, second))
    with pytest.raises(RuntimeError, match="index creation failed"), ExitStack() as undo:
        runner._apply_variant(undo, SimpleNamespace(conn=object()), variant)

    assert statements == [
        first.create_sql,
        second.create_sql,
        "CREATE INDEX `fk_model_task` ON `model` (`task_id`)",
        first.drop_sql,
    ]


def test_existing_experiment_index_is_untouched(monkeypatch):
    monkeypatch.setattr(runner, "_index_columns", Mock(return_value={"ix_existing": ("likes",)}))
    execute = Mock()
    monkeypatch.setattr(runner, "fetch", execute)
    variant = Variant("existing", indexes=(IndexDef("model", "ix_existing", "likes"),))

    with pytest.raises(RuntimeError, match="already exists"), ExitStack() as undo:
        runner._apply_variant(undo, SimpleNamespace(conn=object()), variant)

    execute.assert_not_called()


def test_summarize_statistics():
    s = runner.summarize([3.0, 1.0, 2.0])
    assert s["median_ms"] == 2.0 and s["min_ms"] == 1.0 and s["max_ms"] == 3.0
    assert s["stdev_ms"] == 1.0
    assert runner.summarize([5.0])["stdev_ms"] == 0.0


def test_slug_is_filesystem_safe():
    assert runner.slug("INDEX(task_id, downloads_30d)") == "index-task-id-downloads-30d"
    assert runner.slug("!!!") == "x"
