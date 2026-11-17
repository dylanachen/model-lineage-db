"""Check weekly selection and local Parquet slimming without network requests."""

from modellineage.acquisition.weekly_snapshots import register_tracked, select_weeks, slim_week
from modellineage.common import duck


def test_select_weeks_keeps_latest_and_steps_back():
    weeks = {d: [] for d in ["2026-09-02", "2026-09-09", "2026-09-16", "2026-09-23"]}
    assert select_weeks(weeks, every=2) == ["2026-09-09", "2026-09-23"]
    assert select_weeks(weeks, since="2026-09-10") == ["2026-09-16", "2026-09-23"]
    assert select_weeks(weeks, limit=1) == ["2026-09-23"]


def test_slim_week_keeps_only_tracked_models(snapshot, tmp_path):
    out = tmp_path / "slim"
    out.mkdir()
    with duck.connect(tmp_path / "spill") as conn:
        assert register_tracked(conn, snapshot["manifest"]) == 1
        files = snapshot["manifest"]["files"]["models"]
        assert slim_week(conn, "2026-09-23", files, out) == 1
        rows = conn.execute(
            f"SELECT _id, downloads, likes FROM '{out / '2026-09-23.parquet'}'"
        ).fetchall()
        assert rows == [("o2", 50, 1)]
        assert not list(out.glob("*.partial"))


def test_slim_week_skips_files_without_metrics(snapshot, tmp_path):
    source = tmp_path / "missing.parquet"
    duck.write_records_parquet([{"_id": "o2"}], source, {"_id": "VARCHAR"})
    with duck.connect(tmp_path / "spill") as conn:
        register_tracked(conn, snapshot["manifest"])
        assert slim_week(conn, "2026-09-23", [str(source)], tmp_path) == 0
        assert not (tmp_path / "2026-09-23.parquet").exists()
