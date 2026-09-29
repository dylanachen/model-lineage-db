"""Phase 2 - build `data/processed/<table>.csv` for every table in `sql/schema/`.

Status: the table builders are written after profiling confirms the raw schema
(see docs/design.md, "Transform plan"). This module already fixes the contract between
this phase and the loader so both sides can be built and tested independently.

Output contract (checked by `modellineage.database.load_tables`):
    * one file per table, named `<table>.csv`, in `data/processed/`
    * header row = the table's column names; columns may be a subset (omitted ones get defaults)
    * written with `modellineage.common.duck.copy_to_csv` (all values quoted, NULL as bare NULL)
    * integer surrogate keys are assigned here, so every foreign key already resolves
    * booleans cast to 0/1, timestamps cast to naive UTC `TIMESTAMP`

Planned steps (in order):
    1. lookups   author, task, library, license, tag (free-form tags after noise filtering)
    2. entities  model, dataset, paper (hub_id -> integer id maps kept as DuckDB tables)
    3. links     model_tag, model_dataset (dataset: tags), model_paper (arxiv: tags, template
                 IDs removed), model_lineage (baseModels edges whose parent resolves, no self-loops)
    4. history   model_snapshot from weekly snapshots + daily collector files, thresholded
    5. report    row counts and dropped-reference counts -> data/processed/transform_report.md
"""

from __future__ import annotations

from pathlib import Path

import duckdb

from modellineage.common.duck import copy_to_csv


def write_table(con: duckdb.DuckDBPyConnection, table: str, select_sql: str, out_dir: Path) -> int:
    """Write one table's CSV according to the output contract; returns its row count."""
    return copy_to_csv(con, select_sql, out_dir / f"{table}.csv")


def main(argv: list[str] | None = None) -> None:
    raise SystemExit(
        "The transform phase is implemented after profiling confirms the raw schema. "
        "Run `lineage-profile` first; see docs/design.md (Transform plan)."
    )


if __name__ == "__main__":
    main()
