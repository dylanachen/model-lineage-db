"""Fetch weekly popularity history for tracked models from `hfmlsoc/hub_weekly_snapshots`.

Each weekly models file is ~1.5 GB, but Parquet stores columns separately, so DuckDB reads only
`_id`, `downloads`, and `likes` over HTTP (roughly 60-70 MB per week) and keeps only the models
tracked in `model_snapshot` (all-time downloads >= the threshold in transform/rules.py).
Output: one small file per week, `data/raw/weekly/slim/<YYYY-MM-DD>.parquet`.

Runs are resumable: weeks already on disk are skipped.

    lineage-weekly                    # every available week
    lineage-weekly --every 2          # every second week (halves the transfer)
    lineage-weekly --since 2025-09-01 --limit 4
"""

from __future__ import annotations

import argparse
import os
from pathlib import Path

import duckdb

from modellineage.common import duck, hub
from modellineage.common.config import load_settings
from modellineage.common.duck import literal
from modellineage.common.log import get_logger
from modellineage.transform import rules

log = get_logger(__name__)
REQUIRED_COLUMNS = ("_id", "downloads", "likes")


def remote_weeks(revision: str | None = None) -> tuple[str, dict[str, list[str]]]:
    """(commit sha, {week date: [hf:// urls]}) for the weekly models snapshots."""
    from huggingface_hub import HfApi

    api = HfApi()
    sha = api.dataset_info(hub.WEEKLY, revision=revision).sha
    weeks: dict[str, list[str]] = {}
    for entry in api.list_repo_tree(
        hub.WEEKLY, path_in_repo="models", repo_type="dataset", recursive=True, revision=sha
    ):
        parts = entry.path.split("/")
        if entry.path.endswith(".parquet") and len(parts) >= 3:
            weeks.setdefault(parts[1], []).append(f"hf://datasets/{hub.WEEKLY}@{sha}/{entry.path}")
    return sha, weeks


def local_weeks(source_dir: Path) -> dict[str, list[str]]:
    """{week date: [paths]} for a local mirror laid out as <source_dir>/<date>/*.parquet."""
    weeks: dict[str, list[str]] = {}
    for path in sorted(source_dir.glob("*/*.parquet")):
        weeks.setdefault(path.parent.name, []).append(path.as_posix())
    return weeks


def select_weeks(
    weeks: dict[str, list[str]], every: int = 1, since: str | None = None, limit: int | None = None
) -> list[str]:
    dates = sorted(d for d in weeks if not since or d >= since)[::-1][::every][::-1]
    return dates[-limit:] if limit else dates


def register_tracked(con: duckdb.DuckDBPyConnection, manifest: dict) -> int:
    """Table `tracked(object_id)` of models above the snapshot threshold in the pinned snapshot."""
    files = ", ".join(literal(Path(p).as_posix()) for p in manifest["files"]["models"])
    con.execute(f"""CREATE OR REPLACE TABLE tracked AS
        SELECT DISTINCT _id AS object_id FROM read_parquet([{files}])
        WHERE downloadsAllTime >= {rules.SNAPSHOT_MIN_ALL_TIME_DOWNLOADS}""")
    return con.execute("SELECT count(*) FROM tracked").fetchone()[0]


def slim_week(con: duckdb.DuckDBPyConnection, date: str, urls: list[str], out_dir: Path) -> int:
    """Write the tracked models' popularity for one week; returns rows written."""
    sources = "[" + ", ".join(literal(u) for u in urls) + "]"
    columns = {
        r[0]
        for r in con.execute(
            f"DESCRIBE SELECT * FROM read_parquet({sources}, union_by_name = true)"
        ).fetchall()
    }
    missing = [c for c in REQUIRED_COLUMNS if c not in columns]
    if missing:
        log.warning("%s: skipped, columns %s missing", date, missing)
        return 0
    out = out_dir / f"{date}.parquet"
    partial = out.with_suffix(".partial")
    con.execute(f"""COPY (
            SELECT w._id, DATE {literal(date)} AS snapshot_date, w.downloads, w.likes
            FROM read_parquet({sources}, union_by_name = true) w
            WHERE w._id IN (SELECT object_id FROM tracked)
        ) TO {literal(partial.as_posix())} (FORMAT parquet)""")
    partial.rename(out)  # only complete files count as done, so interrupted runs resume cleanly
    return con.execute(f"SELECT count(*) FROM read_parquet({literal(out.as_posix())})").fetchone()[
        0
    ]


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--every", type=int, default=1, help="keep every Nth week")
    parser.add_argument("--since", help="first week to fetch (YYYY-MM-DD)")
    parser.add_argument("--limit", type=int, help="fetch at most the N most recent selected weeks")
    parser.add_argument("--source-dir", type=Path, help="local mirror <dir>/<date>/*.parquet")
    args = parser.parse_args(argv)

    settings = load_settings()
    out_dir = settings.weekly_slim_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    con = duck.connect(settings.interim_dir / "duckdb_tmp")

    if args.source_dir:
        weeks = local_weeks(args.source_dir)
    else:
        token = os.getenv("HF_TOKEN")
        if token:  # authenticated requests get higher rate limits; the token is never logged
            con.execute(f"CREATE SECRET hf_token (TYPE huggingface, TOKEN {literal(token)})")
        sha, weeks = remote_weeks()
        log.info("%s @ %s: %d weekly model snapshots available", hub.WEEKLY, sha, len(weeks))

    tracked = register_tracked(con, hub.load_manifest(settings.hub_stats_dir))
    log.info(
        "Tracking %s models (all-time downloads >= %s)",
        f"{tracked:,}",
        f"{rules.SNAPSHOT_MIN_ALL_TIME_DOWNLOADS:,}",
    )
    todo = [
        d
        for d in select_weeks(weeks, args.every, args.since, args.limit)
        if not (out_dir / f"{d}.parquet").exists()
    ]
    log.info("%d week(s) to fetch", len(todo))
    for i, date in enumerate(todo, 1):
        rows = slim_week(con, date, weeks[date], out_dir)
        log.info("[%d/%d] %s  %s rows", i, len(todo), date, f"{rows:,}")


if __name__ == "__main__":
    main()
