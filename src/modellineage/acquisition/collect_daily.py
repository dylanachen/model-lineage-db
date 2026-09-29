"""Collect today's top-N models by downloads from the Hugging Face Hub API.

Each run writes one Parquet file, `<collector_dir>/<YYYY-MM-DD>.parquet`, containing popularity
metrics for the N most-downloaded models. Accumulated daily files feed the `model_snapshot`
table alongside the historical weekly snapshots.

    lineage-collect                    # top 20,000 models -> data/raw/collector/
    lineage-collect --top-n 50000
    lineage-collect --upload           # also push the file to HF_SNAPSHOT_REPO (private dataset)

Authentication: huggingface_hub reads HF_TOKEN from the environment; the token is never logged.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import tempfile
from pathlib import Path

import duckdb

from modellineage.common.config import load_settings
from modellineage.common.duck import literal
from modellineage.common.log import get_logger

log = get_logger(__name__)

EXPAND = [
    "author",
    "pipeline_tag",
    "library_name",
    "createdAt",
    "lastModified",
    "downloads",
    "downloadsAllTime",
    "likes",
    "trendingScore",
]


def _iso(value: object) -> str | None:
    return value.isoformat() if isinstance(value, dt.datetime | dt.date) else None


def fetch_top_models(top_n: int) -> list[dict]:
    """Top-N models by 30-day downloads, flattened to plain records."""
    from huggingface_hub import HfApi

    collected_at = dt.datetime.now(dt.UTC)
    records = []
    for rank, info in enumerate(
        HfApi().list_models(sort="downloads", limit=top_n, expand=EXPAND), 1
    ):
        records.append(
            {
                "snapshot_date": collected_at.date().isoformat(),
                "collected_at_utc": collected_at.isoformat(timespec="seconds"),
                "rank": rank,
                "model_hub_id": info.id,
                "author": info.author,
                "pipeline_tag": info.pipeline_tag,
                "library_name": info.library_name,
                "created_at": _iso(info.created_at),
                "last_modified": _iso(info.last_modified),
                "downloads_30d": info.downloads,
                "downloads_all_time": info.downloads_all_time,
                "likes": info.likes,
                "trending_score": info.trending_score,
            }
        )
    return records


def write_parquet(records: list[dict], path: Path) -> None:
    """Write records to Parquet via DuckDB (keeps the dependency list short)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        staging = Path(tmp) / "records.jsonl"
        staging.write_text("\n".join(json.dumps(r) for r in records), encoding="utf-8")
        duckdb.execute(
            f"COPY (SELECT * FROM read_json({literal(staging.as_posix())}, "
            "format = 'newline_delimited')) "
            f"TO {literal(path.as_posix())} (FORMAT parquet)"
        )


def upload(path: Path, repo_id: str) -> None:
    """Push the day's file to a private dataset repo (created on first use)."""
    from huggingface_hub import HfApi

    api = HfApi()
    api.create_repo(repo_id, repo_type="dataset", private=True, exist_ok=True)
    api.upload_file(
        path_or_fileobj=str(path),
        path_in_repo=f"daily/{path.name}",
        repo_id=repo_id,
        repo_type="dataset",
        commit_message=f"Daily snapshot {path.stem}",
    )


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--top-n", type=int, default=20_000)
    parser.add_argument("--out-dir", type=Path, help="default: data/raw/collector")
    parser.add_argument("--upload", action="store_true", help="push to HF_SNAPSHOT_REPO")
    args = parser.parse_args(argv)

    settings = load_settings()
    out_dir = args.out_dir or settings.collector_dir

    records = fetch_top_models(args.top_n)
    if not records:
        raise SystemExit("The Hub API returned no models - not writing an empty snapshot.")
    path = out_dir / f"{records[0]['snapshot_date']}.parquet"
    write_parquet(records, path)
    log.info("Wrote %d models to %s", len(records), path)

    if args.upload:
        if not settings.hf_snapshot_repo:
            raise SystemExit("--upload requires HF_SNAPSHOT_REPO to be set.")
        upload(path, settings.hf_snapshot_repo)
        log.info("Uploaded to dataset repo %s", settings.hf_snapshot_repo)


if __name__ == "__main__":
    main()
