"""Create the project tables from `sql/schema/`.

Files named `NN_*.sql` run in numeric order. `99_drop_all.sql` is only run with --reset.

    lineage-schema                 # create tables (fails if they already exist)
    lineage-schema --reset --yes   # drop everything first, then recreate (destroys data)
"""

from __future__ import annotations

import argparse
from pathlib import Path

from modellineage.common.config import SQL_DIR, load_settings
from modellineage.common.db import connect, execute_script
from modellineage.common.log import get_logger

log = get_logger(__name__)
SCHEMA_DIR = SQL_DIR / "schema"
DROP_FILE = "99_drop_all.sql"


def schema_files(directory: Path = SCHEMA_DIR) -> list[Path]:
    """Creation scripts in execution order (the drop script excluded)."""
    return sorted(p for p in directory.glob("[0-9][0-9]_*.sql") if p.name != DROP_FILE)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--reset", action="store_true", help="drop all project tables first")
    parser.add_argument("--yes", action="store_true", help="confirm --reset")
    args = parser.parse_args(argv)
    if args.reset and not args.yes:
        raise SystemExit("--reset deletes all loaded data; re-run with --reset --yes to confirm.")

    settings = load_settings()
    log.info("Target: %s", settings.mysql.describe())
    with connect(settings.mysql) as conn:
        if args.reset:
            count = execute_script(conn, (SCHEMA_DIR / DROP_FILE).read_text(encoding="utf-8"))
            log.info("Reset: ran %d drop statements", count)
        for path in schema_files():
            count = execute_script(conn, path.read_text(encoding="utf-8"))
            log.info("Applied %s (%d statements)", path.name, count)


if __name__ == "__main__":
    main()
