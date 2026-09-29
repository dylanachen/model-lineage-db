"""Download the hub-stats snapshot pinned to a commit and record it in a manifest.

lineage-download                   # uses HUB_STATS_REVISION from .env (default: main)
lineage-download --revision <sha>  # reproduce a specific snapshot
"""

from __future__ import annotations

import argparse

from modellineage.common import hub
from modellineage.common.config import load_settings
from modellineage.common.log import get_logger

log = get_logger(__name__)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--revision", help="branch or commit SHA (default: HUB_STATS_REVISION)")
    args = parser.parse_args(argv)

    settings = load_settings()
    revision = args.revision or settings.hub_stats_revision
    log.info("Downloading %s @ %s into %s", hub.HUB_STATS, revision, settings.hub_stats_dir)
    manifest = hub.download_hub_stats(settings.hub_stats_dir, revision)

    for subset, files in manifest["files"].items():
        log.info("  %-13s %d file(s)", subset, len(files))
    sha = manifest["resolved_sha"]
    log.info("Resolved commit: %s", sha)
    if revision != sha:
        log.info(
            "To pin this snapshot for every later phase, set HUB_STATS_REVISION=%s in .env", sha
        )


if __name__ == "__main__":
    main()
