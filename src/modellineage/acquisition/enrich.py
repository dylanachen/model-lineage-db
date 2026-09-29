"""Enrich references the bulk snapshot cannot resolve, using the Hub API.

1. Dataset aliases: many `dataset:` tags use legacy names (`glue`, `squad`, `imdb`, ...) of
   datasets that were later moved under an organization. `dataset_info` follows the move and
   returns the current id. The most-referenced unresolved names are looked up.
2. Papers: arXiv ids referenced by models but missing from the bulk papers split.

Writes `data/raw/enrichment/dataset_aliases.parquet` and `papers.parquet`, which
`lineage-transform` picks up automatically. Re-running overwrites both files.

    lineage-enrich                 # top 500 unresolved dataset names + all missing papers
    lineage-enrich --datasets 200
"""

from __future__ import annotations

import argparse
import tempfile
from collections.abc import Iterable
from pathlib import Path
from typing import Any

from modellineage.common import duck, hub
from modellineage.common.config import load_settings
from modellineage.common.log import get_logger
from modellineage.transform import build_tables as bt
from modellineage.transform import rules

log = get_logger(__name__)

ALIAS_COLUMNS = {"alias": "VARCHAR", "canonical": "VARCHAR", "status": "VARCHAR"}
PAPER_COLUMNS = {
    "arxiv_id": "VARCHAR",
    "title": "VARCHAR",
    "published_at": "DATE",
    "upvotes": "BIGINT",
    "github_repo": "VARCHAR",
}


def unresolved_dataset_names(t: bt.Transform, top: int) -> list[str]:
    placeholders = bt._in(rules.PLACEHOLDER_DATASETS)
    return [
        r[0]
        for r in t.con.execute(f"""
        SELECT r.val FROM mt r LEFT JOIN dd d ON d.hub_id = r.val
        WHERE r.prefix = 'dataset' AND d.hub_id IS NULL AND lower(r.val) NOT IN {placeholders}
        GROUP BY r.val ORDER BY count(*) DESC, r.val LIMIT {int(top)}""").fetchall()
    ]


def missing_paper_ids(t: bt.Transform) -> list[str]:
    template = bt._in(rules.TEMPLATE_ARXIV_IDS)
    have_split = "papers" in {r[0] for r in t.con.execute("SHOW TABLES").fetchall()}
    known = "SELECT CAST(id AS VARCHAR) FROM papers" if have_split else "SELECT NULL WHERE false"
    return [
        r[0]
        for r in t.con.execute(f"""
        SELECT DISTINCT regexp_replace(val, 'v[0-9]+$', '') AS arxiv_id FROM mt
        WHERE prefix = 'arxiv' AND length(val) <= {rules.MAX_ARXIV_ID_LEN}
          AND regexp_replace(val, 'v[0-9]+$', '') NOT IN {template}
          AND regexp_replace(val, 'v[0-9]+$', '') NOT IN ({known})
        ORDER BY 1""").fetchall()
    ]


def resolve_aliases(api: Any, names: Iterable[str]) -> list[dict]:
    """Look up each legacy name; `canonical` is the dataset's current id, or None if not found."""
    records = []
    for name in names:
        try:
            canonical, status = api.dataset_info(name).id, "resolved"
        except Exception as exc:  # noqa: BLE001 - not found, gated, or removed: record and continue
            canonical, status = None, type(exc).__name__
        records.append(
            {"alias": name, "canonical": canonical if canonical != name else None, "status": status}
        )
    return records


def fetch_papers(api: Any, arxiv_ids: Iterable[str]) -> list[dict]:
    records = []
    for arxiv_id in arxiv_ids:
        try:
            info = api.paper_info(arxiv_id)
        except Exception:  # noqa: BLE001 - papers not on the Hub stay as stub rows
            continue
        published = getattr(info, "published_at", None)
        records.append(
            {
                "arxiv_id": arxiv_id,
                "title": getattr(info, "title", None),
                "published_at": published.date().isoformat() if published else None,
                "upvotes": getattr(info, "upvotes", None),
                "github_repo": getattr(info, "github_repo", None),
            }
        )
    return records


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument(
        "--datasets",
        type=int,
        default=500,
        help="how many of the most-referenced unresolved dataset names to look up",
    )
    args = parser.parse_args(argv)

    from huggingface_hub import HfApi

    settings = load_settings()
    con = duck.connect(settings.interim_dir / "duckdb_tmp")
    duck.register_hub_views(con, hub.load_manifest(settings.hub_stats_dir))
    with tempfile.TemporaryDirectory() as tmp:
        t = bt.Transform(con, Path(tmp))
        for step in (bt.stage_models, bt.stage_tags, bt.stage_datasets):
            step(t)

        api = HfApi()
        names = unresolved_dataset_names(t, args.datasets)
        log.info("Looking up %d unresolved dataset names", len(names))
        aliases = resolve_aliases(api, names)
        resolved = sum(1 for a in aliases if a["canonical"])
        log.info("  %d resolved to a current dataset id", resolved)

        ids = missing_paper_ids(t)
        log.info("Fetching %d papers missing from the bulk split", len(ids))
        papers = fetch_papers(api, ids)
        log.info("  %d found on the Hub", len(papers))

    out = settings.enrichment_dir
    duck.write_records_parquet(
        aliases or [dict.fromkeys(ALIAS_COLUMNS)], out / "dataset_aliases.parquet", ALIAS_COLUMNS
    )
    if papers:
        duck.write_records_parquet(papers, out / "papers.parquet", PAPER_COLUMNS)
    log.info("Enrichment written to %s", out)


if __name__ == "__main__":
    main()
