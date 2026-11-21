import pytest

from modellineage.experiments.spec import HistogramDef, IndexDef, parse_spec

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


@pytest.mark.parametrize("buckets", [-1, 1025, True, "64", 2.5])
def test_bad_histogram_bucket_count_rejected(buckets):
    with pytest.raises(ValueError, match="buckets"):
        HistogramDef("model", "task_id", buckets)


def test_histograms_parse_and_validate_identifiers():
    histograms = [{"table": "model", "column": "task_id"}]
    spec = parse_spec(base(variants=[{"label": "histogram", "histograms": histograms}]))
    assert spec.variants[0].histograms == (HistogramDef("model", "task_id", 64),)
    assert HistogramDef("model", "task_id", 0).sql == (
        "ANALYZE TABLE `model` DROP HISTOGRAM ON `task_id`"
    )
    assert HistogramDef("model", "task_id", 64).sql.endswith("WITH 64 BUCKETS")
    with pytest.raises(ValueError, match="column name"):
        HistogramDef("model", "task_id; DROP TABLE model")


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
