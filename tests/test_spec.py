import pytest

from modellineage.experiments.spec import IndexDef, parse_spec

QUERY = "sql/queries/q01_top_models_for_task.sql"


def base(**extra):
    return {"name": "e_test", "query": QUERY, **extra}


def test_defaults_give_one_baseline_and_one_condition():
    spec = parse_spec(base())
    assert [v.label for v in spec.variants] == ["baseline"]
    assert [c.label for c in spec.conditions] == ["default"]
    assert spec.repetitions == 7


def test_index_sql_is_generated_from_validated_parts():
    index = IndexDef(table="model", name="ix_t", columns="task_id, downloads_30d DESC")
    assert index.create_sql == "CREATE INDEX `ix_t` ON `model` (task_id, downloads_30d DESC)"
    assert index.drop_sql == "DROP INDEX `ix_t` ON `model`"


@pytest.mark.parametrize("columns", ["task_id); DROP TABLE model; --", "", "a,,b"])
def test_index_columns_injection_rejected(columns):
    with pytest.raises(ValueError):
        IndexDef(table="model", name="ix", columns=columns)


def test_bad_session_variable_rejected():
    with pytest.raises(ValueError):
        parse_spec(base(session={"sort_buffer_size; DROP": 1}))


def test_unknown_param_rejected_at_load_time():
    with pytest.raises(KeyError):
        parse_spec(base(conditions=[{"label": "x", "params": {"nope": 1}}]))


def test_duplicate_labels_and_index_names_rejected():
    with pytest.raises(ValueError):
        parse_spec(base(variants=[{"label": "a"}, {"label": "a"}]))
    ix = [{"table": "model", "name": "ix", "columns": "task_id"}]
    with pytest.raises(ValueError):
        parse_spec(base(variants=[{"label": "a", "indexes": ix}, {"label": "b", "indexes": ix}]))


def test_repository_specs_are_valid():
    from pathlib import Path

    from modellineage.common.config import EXPERIMENTS_DIR
    from modellineage.experiments.spec import load_spec

    specs = sorted(Path(EXPERIMENTS_DIR / "specs").glob("*.toml"))
    assert specs
    for path in specs:
        load_spec(path)
