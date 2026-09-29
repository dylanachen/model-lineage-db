"""Hugging Face data sources and reproducible (commit-pinned) downloads.

Sources
    HUB_STATS  daily Parquet snapshot of Hub metadata (models, datasets, arxiv_papers, ...)
    WEEKLY     weekly historical snapshots used for the model_snapshot table

Every download records the exact commit SHA in a manifest so later phases (and the report)
can state precisely which snapshot the database was built from.
"""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

HUB_STATS = "cfahlgren1/hub-stats"
WEEKLY = "hfmlsoc/hub_weekly_snapshots"
SUBSETS = ("models", "datasets", "arxiv_papers")
MANIFEST_NAME = "manifest.json"


def _select_subset_files(files: list[str]) -> dict[str, list[str]]:
    """Map each subset to its Parquet files (`<subset>.parquet` or `<subset>/...` layouts)."""
    parquet = [f for f in files if f.endswith(".parquet")]
    chosen: dict[str, list[str]] = {}
    for key in SUBSETS:
        match = [f for f in parquet if Path(f).stem == key or f.startswith(f"{key}/")]
        if not match and key == "arxiv_papers":
            match = [f for f in parquet if "arxiv" in f.lower()]
        chosen[key] = sorted(match)
    return chosen


def download_hub_stats(dest: Path, revision: str = "main") -> dict:
    """Download the subsets we use, pinned to the commit that `revision` resolves to.

    Returns the manifest (also written to `dest/manifest.json`).
    """
    from huggingface_hub import HfApi, hf_hub_download  # imported lazily: network-only path

    api = HfApi()
    sha = api.dataset_info(HUB_STATS, revision=revision).sha
    files = api.list_repo_files(HUB_STATS, repo_type="dataset", revision=sha)
    chosen = _select_subset_files(files)

    dest.mkdir(parents=True, exist_ok=True)
    local: dict[str, list[str]] = {}
    for key, remote_files in chosen.items():
        local[key] = [
            hf_hub_download(HUB_STATS, f, repo_type="dataset", revision=sha, local_dir=str(dest))
            for f in remote_files
        ]

    manifest = {
        "repo": HUB_STATS,
        "revision_requested": revision,
        "resolved_sha": sha,
        "downloaded_at_utc": dt.datetime.now(dt.UTC).isoformat(timespec="seconds"),
        "all_parquet_files_in_repo": sorted(f for f in files if f.endswith(".parquet")),
        "files": local,
    }
    (dest / MANIFEST_NAME).write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return manifest


def load_manifest(dest: Path) -> dict:
    path = dest / MANIFEST_NAME
    if not path.is_file():
        raise FileNotFoundError(f"{path} not found - run `lineage-download` first.")
    return json.loads(path.read_text(encoding="utf-8"))
