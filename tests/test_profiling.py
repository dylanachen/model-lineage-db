"""Keep profiling usable when metadata has missing fields or cyclic lineage."""

import duckdb

from modellineage.common import duck
from modellineage.profiling import profile_hub_stats as profiling


def test_profiling_sections_handle_the_snapshot_quirks(snapshot):
    with duckdb.connect() as conn:
        report = profiling.Report()
        profile = profiling.Profile(conn, report)
        profile.schemas = duck.register_hub_views(conn, snapshot["manifest"])
        for section in (
            profiling.schema_counts,
            profiling.model_metrics,
            profiling.task_distributions,
            profiling.tag_metrics,
            profiling.reference_checks,
            profiling.lineage_metrics,
            profiling.dataset_authors,
            profiling.paper_metrics,
            profiling.parameter_counts,
            profiling.table_estimates,
        ):
            profiling.section(profile, section.__name__, section)
        assert not any("**ERROR" in line for line in report.lines)
        assert profile.stats["models_rows"] == 6
        assert profile.stats["datasets_rows"] == 2


def test_lineage_depth_stops_on_cycles():
    with duckdb.connect() as conn:
        conn.execute(
            "CREATE TABLE edges AS SELECT * FROM (VALUES ('a', 'b'), ('b', 'a')) t(child, parent)"
        )
        assert profiling._lineage_depth(conn, max_iterations=3) == (3, False)
