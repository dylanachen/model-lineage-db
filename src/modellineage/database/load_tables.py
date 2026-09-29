"""Bulk-load `data/processed/<table>.csv` into MySQL, then verify and report.

Steps
    1. For each table (parents before children) with a CSV present: TRUNCATE, then
       LOAD DATA LOCAL INFILE with foreign-key and unique checks off for speed.
    2. ANALYZE TABLE so optimizer statistics reflect the new data.
    3. Integrity: count orphaned foreign-key values for every declared FK.
    4. Report exact row counts plus data/index sizes -> data/processed/load_report.md.

    lineage-load
    lineage-load --tables model model_tag     # reload a subset
"""

from __future__ import annotations

import argparse
import csv
import time
from pathlib import Path

from pymysql.connections import Connection

from modellineage.common.config import load_settings
from modellineage.common.db import connect, fetch, scalar
from modellineage.common.duck import CSV_NULL
from modellineage.common.log import get_logger
from modellineage.common.markdown import table as md_table

log = get_logger(__name__)

# Parents before children, matching the foreign keys in sql/schema/.
TABLE_ORDER = [
    "author",
    "task",
    "library",
    "license",
    "tag",
    "model",
    "dataset",
    "paper",
    "model_tag",
    "model_dataset",
    "model_lineage",
    "model_paper",
    "model_snapshot",
]
assert CSV_NULL == "NULL", "the LOAD DATA dialect below assumes NULL is written as bare NULL"


def q(name: str) -> str:
    """Quote a MySQL identifier."""
    return "`" + name.replace("`", "``") + "`"


def csv_header(path: Path) -> list[str]:
    with path.open(newline="", encoding="utf-8") as f:
        return next(csv.reader(f))


def table_columns(conn: Connection, table: str) -> set[str]:
    _, rows = fetch(
        conn,
        "SELECT column_name FROM information_schema.columns "
        "WHERE table_schema = DATABASE() AND table_name = %s",
        (table,),
    )
    return {r[0] for r in rows}


def load_csv(conn: Connection, table: str, path: Path) -> tuple[int, list[tuple]]:
    """TRUNCATE + LOAD DATA one table. Returns (rows loaded, first warnings)."""
    header = csv_header(path)
    unknown = set(header) - table_columns(conn, table)
    if unknown:
        raise ValueError(f"{path.name}: columns not in table {table}: {sorted(unknown)}")

    columns = ", ".join(q(c) for c in header)
    with conn.cursor() as cur:
        cur.execute(f"TRUNCATE TABLE {q(table)}")
        cur.execute(
            f"LOAD DATA LOCAL INFILE %s INTO TABLE {q(table)} CHARACTER SET utf8mb4 "
            "FIELDS TERMINATED BY ',' OPTIONALLY ENCLOSED BY '\"' ESCAPED BY '' "
            "LINES TERMINATED BY '\\n' IGNORE 1 LINES "
            f"({columns})",
            (str(path.resolve()),),
        )
        loaded = cur.rowcount
        cur.execute("SHOW WARNINGS LIMIT 5")
        warnings = list(cur.fetchall())
    return loaded, warnings


def orphan_checks(conn: Connection) -> list[tuple]:
    """(constraint, child.column -> parent.column, orphan count) for every FK in the schema."""
    _, fks = fetch(
        conn,
        """
        SELECT constraint_name, table_name, column_name,
               referenced_table_name, referenced_column_name
        FROM information_schema.key_column_usage
        WHERE table_schema = DATABASE() AND referenced_table_name IS NOT NULL
        ORDER BY table_name, constraint_name""",
    )
    results = []
    for name, child, column, parent, parent_column in fks:
        orphans = scalar(
            conn,
            f"""
            SELECT COUNT(*) FROM {q(child)} c LEFT JOIN {q(parent)} p
              ON p.{q(parent_column)} = c.{q(column)}
            WHERE c.{q(column)} IS NOT NULL AND p.{q(parent_column)} IS NULL""",
        )
        results.append((name, f"{child}.{column} -> {parent}.{parent_column}", orphans))
    return results


def size_report(conn: Connection) -> list[tuple]:
    _, rows = fetch(
        conn,
        """
        SELECT table_name, data_length, index_length FROM information_schema.tables
        WHERE table_schema = DATABASE() AND table_type = 'BASE TABLE' ORDER BY table_name""",
    )
    report = []
    for name, data_bytes, index_bytes in rows:
        exact = scalar(conn, f"SELECT COUNT(*) FROM {q(name)}")
        report.append((name, exact, round(data_bytes / 2**20, 1), round(index_bytes / 2**20, 1)))
    return report


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--tables", nargs="*", help="subset of tables to (re)load")
    parser.add_argument("--in-dir", type=Path, help="default: data/processed")
    args = parser.parse_args(argv)

    settings = load_settings()
    in_dir = args.in_dir or settings.processed_dir
    targets = [t for t in TABLE_ORDER if not args.tables or t in args.tables]
    lines = [f"# Load report\n\nTarget `{settings.mysql.describe()}`, source `{in_dir}`.\n"]

    with connect(settings.mysql, local_infile=True) as conn:
        with conn.cursor() as cur:
            cur.execute("SET SESSION foreign_key_checks = 0, unique_checks = 0")
        loads = []
        for table in targets:
            path = in_dir / f"{table}.csv"
            if not path.is_file():
                log.info("%-15s skipped (no %s)", table, path.name)
                continue
            started = time.time()
            loaded, warnings = load_csv(conn, table, path)
            elapsed = time.time() - started
            log.info(
                "%-15s %12s rows  %6.1fs  %d warning(s)",
                table,
                f"{loaded:,}",
                elapsed,
                len(warnings),
            )
            for warning in warnings:
                log.warning("  %s", warning)
            loads.append((table, loaded, round(elapsed, 1), len(warnings)))
        with conn.cursor() as cur:
            cur.execute("SET SESSION foreign_key_checks = 1, unique_checks = 1")
            for table, *_ in loads:
                cur.execute(f"ANALYZE TABLE {q(table)}")
                cur.fetchall()

        orphans = orphan_checks(conn)
        sizes = size_report(conn)

    bad = [o for o in orphans if o[2]]
    lines += [
        "## Loaded\n",
        md_table(["table", "rows", "seconds", "warnings"], loads, None),
        "## Foreign-key integrity\n",
        md_table(["constraint", "reference", "orphans"], orphans, None),
        "## Table sizes\n",
        md_table(["table", "rows", "data MiB", "index MiB"], sizes, None),
    ]
    report_path = in_dir / "load_report.md"
    report_path.write_text("\n".join(lines), encoding="utf-8")
    log.info("Report written to %s", report_path)
    if bad:
        raise SystemExit(f"{len(bad)} foreign key(s) have orphaned values - see {report_path}")


if __name__ == "__main__":
    main()
