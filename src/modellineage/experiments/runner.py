"""Run each experiment variant and condition, saving plans, timings, and counters.

Temporary indexes, visibility, and histograms are restored after each variant, including failures.
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import re
import shlex
import statistics
import subprocess
import time
from collections.abc import Callable, Sequence
from contextlib import ExitStack
from pathlib import Path

import pymysql
from pymysql.connections import Connection

from modellineage.common.config import EXPERIMENTS_DIR, load_settings
from modellineage.common.db import fetch, open_connection, scalar, server_variables, session_status
from modellineage.common.log import get_logger
from modellineage.common.markdown import table as md_table
from modellineage.common.sqlfiles import Query
from modellineage.experiments.spec import (
    Condition,
    ExperimentSpec,
    HistogramDef,
    IndexDef,
    IndexRef,
    Variant,
    load_spec,
)

log = get_logger(__name__)

SESSION_COUNTERS = (
    "Handler_read_first",
    "Handler_read_key",
    "Handler_read_last",
    "Handler_read_next",
    "Handler_read_prev",
    "Handler_read_rnd",
    "Handler_read_rnd_next",
    "Sort_merge_passes",
    "Sort_range",
    "Sort_rows",
    "Sort_scan",
    "Created_tmp_tables",
    "Created_tmp_disk_tables",
    "Select_full_join",
    "Select_range",
    "Select_scan",
)
POOL_COUNTERS = ("Innodb_buffer_pool_read_requests", "Innodb_buffer_pool_reads")
ENVIRONMENT_VARIABLES = (
    "version",
    "innodb_buffer_pool_size",
    "innodb_page_size",
    "sort_buffer_size",
    "join_buffer_size",
    "tmp_table_size",
    "max_heap_table_size",
    "optimizer_switch",
    "internal_tmp_mem_storage_engine",
)
SUMMARY_COUNTERS = (
    "Handler_read_key",
    "Handler_read_next",
    "Handler_read_prev",  # backward index scans (ORDER BY ... DESC served by an index)
    "Handler_read_rnd_next",
    "Sort_rows",
    "Sort_merge_passes",
    "Innodb_buffer_pool_reads",
)


def summarize(times_ms: Sequence[float]) -> dict[str, float]:
    """Median/min/max/stdev of repeated timings (stdev is 0 for a single run)."""
    return {
        "median_ms": round(statistics.median(times_ms), 3),
        "min_ms": round(min(times_ms), 3),
        "max_ms": round(max(times_ms), 3),
        "stdev_ms": round(statistics.stdev(times_ms), 3) if len(times_ms) > 1 else 0.0,
    }


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:60] or "x"


def _global_status(conn: Connection, names: Sequence[str]) -> dict[str, int]:
    placeholders = ", ".join(["%s"] * len(names))
    _, rows = fetch(
        conn, f"SHOW GLOBAL STATUS WHERE Variable_name IN ({placeholders})", list(names)
    )
    return {k: int(v) for k, v in rows}


def _set_session(conn: Connection, variables: dict[str, int | str]) -> None:
    with conn.cursor() as cur:
        for name, value in variables.items():  # names validated in spec.py; values bound
            cur.execute(f"SET SESSION {name} = %s", (value,))


def _index_visible(conn: Connection, ref: IndexRef) -> bool:
    return (
        scalar(
            conn,
            "SELECT MAX(is_visible) FROM information_schema.statistics WHERE "
            "table_schema = DATABASE() AND table_name = %s AND index_name = %s",
            (ref.table, ref.name),
        )
        == "YES"
    )


class Session:
    """Owns the measurement connection and reconnects after a server restart."""

    def __init__(self, open_conn: Callable[[], Connection], cold_cmd: str | None) -> None:
        self._open, self.cold_cmd = open_conn, cold_cmd
        self.conn = self._open()
        self._status_overhead = self._calibrate()

    def close(self) -> None:
        self.conn.close()

    def _calibrate(self) -> dict[str, int]:
        """Counter increments caused by the SHOW STATUS calls themselves (subtracted later)."""
        before = session_status(self.conn, SESSION_COUNTERS)
        after = session_status(self.conn, SESSION_COUNTERS)
        return {k: after[k] - before[k] for k in SESSION_COUNTERS}

    def restart_cold(self) -> None:
        """Run the configured command and reconnect to MySQL."""
        if not self.cold_cmd:
            return
        self.conn.close()
        subprocess.run(shlex.split(self.cold_cmd), check=True)
        deadline = time.time() + 120
        while True:
            try:
                self.conn = self._open()
                return
            except pymysql.err.OperationalError:
                if time.time() > deadline:
                    raise
                time.sleep(2)

    def timed_run(self, sql: str, params: dict) -> tuple[float, int]:
        with self.conn.cursor() as cur:
            started = time.perf_counter()
            cur.execute(sql, params)
            rows = cur.fetchall()
            return (time.perf_counter() - started) * 1000, len(rows)

    def counted_run(self, sql: str, params: dict) -> tuple[float, int, dict[str, int]]:
        """One run with session-counter and buffer-pool deltas."""
        pool_before = _global_status(self.conn, POOL_COUNTERS)
        before = session_status(self.conn, SESSION_COUNTERS)
        ms, n = self.timed_run(sql, params)
        after = session_status(self.conn, SESSION_COUNTERS)
        pool_after = _global_status(self.conn, POOL_COUNTERS)
        deltas = {k: after[k] - before[k] - self._status_overhead[k] for k in SESSION_COUNTERS}
        deltas.update({k: pool_after[k] - pool_before[k] for k in POOL_COUNTERS})
        return ms, n, deltas

    def text(self, sql: str, params: dict) -> str:
        _, rows = fetch(self.conn, sql, params)
        return "\n".join(str(r[0]) for r in rows).rstrip()


def _index_columns(conn: Connection, table: str) -> dict[str, tuple[str, ...]]:
    """Secondary indexes of a table: {index name: ordered column list}."""
    _, rows = fetch(
        conn,
        "SELECT index_name, column_name FROM information_schema.statistics "
        "WHERE table_schema = DATABASE() AND table_name = %s "
        "AND index_name <> 'PRIMARY' ORDER BY index_name, seq_in_index",
        (table,),
    )
    indexes: dict[str, tuple[str, ...]] = {}
    for name, column in rows:
        indexes[name] = (*indexes.get(name, ()), column)
    return indexes


def _apply_variant(stack: ExitStack, s: Session, variant: Variant) -> dict[str, object]:
    """Apply a variant's indexes and histograms; register undo actions on `stack`.

    InnoDB silently drops an index it created implicitly for a foreign key once a new index
    covers the same leftmost columns. Such indexes are detected and recreated before the
    experiment index is dropped, so the baseline schema is restored exactly.
    """
    build_seconds: dict[str, float] = {}
    replaced: list[str] = []
    for index in variant.indexes:
        before = _index_columns(s.conn, index.table)
        if index.name == "PRIMARY" or index.name in before:
            raise RuntimeError(
                f"index {index.table}.{index.name} already exists - refusing to touch it"
            )
        started = time.time()
        fetch(s.conn, index.create_sql)
        build_seconds[index.name] = round(time.time() - started, 2)
        stack.callback(_drop_index, s, index)
        log.info("  created %s in %.1fs", index.name, build_seconds[index.name])

        current = _index_columns(s.conn, index.table)
        for name, columns in before.items():
            if name not in current:
                replaced.append(f"{index.table}.{name}")
                log.info(
                    "  MySQL dropped implicit FK index %s.%s (now covered by the new index)",
                    index.table,
                    name,
                )
                # Register before the next CREATE can fail; callbacks run in reverse order.
                stack.callback(_recreate_index, s, index.table, name, columns)

    for ref in variant.invisible:
        if not _index_visible(s.conn, ref):
            raise RuntimeError(f"index {ref.table}.{ref.name} is missing or already invisible")
        fetch(s.conn, ref.visibility_sql(False))
        stack.callback(_restore_index, s, ref)
        log.info("  made %s.%s invisible", ref.table, ref.name)
    histograms: dict[str, dict[str, object]] = {}
    for histogram in variant.histograms:
        original = _histogram(s.conn, histogram)
        started = time.perf_counter()
        if histogram.buckets or original is not None:
            _analyze_histogram(s.conn, histogram.sql)
            stack.callback(_restore_histogram, s, histogram, original)
        current = _histogram(s.conn, histogram)
        histograms[f"{histogram.table}.{histogram.column}"] = {
            "setup_seconds": round(time.perf_counter() - started, 3),
            "before": json.loads(original) if original else None,
            "during": json.loads(current) if current else None,
        }
    return {
        "index_build_seconds": build_seconds,
        "implicit_indexes_replaced": replaced,
        "histograms": histograms,
    }


def _histogram(conn: Connection, histogram: HistogramDef) -> str | None:
    return scalar(
        conn,
        "SELECT HISTOGRAM FROM information_schema.column_statistics "
        "WHERE SCHEMA_NAME = DATABASE() AND TABLE_NAME = %s AND COLUMN_NAME = %s",
        (histogram.table, histogram.column),
    )


def _analyze_histogram(conn: Connection, sql: str, params: tuple | None = None) -> None:
    # ANALYZE can report an error as a result row rather than raising a database exception.
    _, messages = fetch(conn, sql, params)
    errors = [row[3] for row in messages if row[2].lower() == "error"]
    if errors:
        raise RuntimeError("histogram change failed: " + "; ".join(errors))


def _restore_histogram(s: Session, histogram: HistogramDef, original: str | None) -> None:
    """Restore absence or the saved distribution; MySQL refreshes its update timestamp."""
    prefix = f"ANALYZE TABLE `{histogram.table}`"
    if original is None:
        if _histogram(s.conn, histogram) is not None:
            _analyze_histogram(s.conn, f"{prefix} DROP HISTOGRAM ON `{histogram.column}`")
    else:
        _analyze_histogram(
            s.conn,
            f"{prefix} UPDATE HISTOGRAM ON `{histogram.column}` USING DATA %s",
            (original,),
        )


def _recreate_index(s: Session, table: str, name: str, columns: tuple[str, ...]) -> None:
    column_list = ", ".join(f"`{c}`" for c in columns)
    fetch(s.conn, f"CREATE INDEX `{name}` ON `{table}` ({column_list})")
    log.info("  recreated %s.%s", table, name)


def _drop_index(s: Session, index: IndexDef) -> None:
    fetch(s.conn, index.drop_sql)
    log.info("  dropped %s", index.name)


def _restore_index(s: Session, ref: IndexRef) -> None:
    fetch(s.conn, ref.visibility_sql(True))
    log.info("  restored %s.%s to visible", ref.table, ref.name)


def _run_cell(
    s: Session, spec: ExperimentSpec, variant: Variant, condition: Condition, plans_dir: Path
) -> dict:
    query: Query = variant.query or spec.query
    params = query.bind({**spec.params, **condition.params})
    session_vars = {**spec.session, **variant.session}
    stem = f"{slug(variant.label)}__{slug(condition.label)}"

    s.restart_cold()
    original_vars = {name: scalar(s.conn, f"SELECT @@SESSION.{name}") for name in session_vars}
    try:
        _set_session(s.conn, session_vars)
        first_ms = None
        warmup_times = []
        for _ in range(spec.warmup):
            ms, _ = s.timed_run(query.sql, params)
            warmup_times.append(ms)
            if first_ms is None:
                first_ms = ms
        counted_ms, n_rows, counters = s.counted_run(query.sql, params)
        if first_ms is None:
            first_ms = counted_ms
        times = [counted_ms] + [
            s.timed_run(query.sql, params)[0] for _ in range(spec.repetitions - 1)
        ]

        (plans_dir / f"{stem}.tree.txt").write_text(
            s.text("EXPLAIN FORMAT=TREE " + query.sql, params) + "\n"
        )
        (plans_dir / f"{stem}.json").write_text(
            s.text("EXPLAIN FORMAT=JSON " + query.sql, params) + "\n"
        )
        (plans_dir / f"{stem}.analyze.txt").write_text(
            s.text("EXPLAIN ANALYZE " + query.sql, params) + "\n"
        )
        (plans_dir / f"{stem}.timings.json").write_text(
            json.dumps(
                {
                    "params": params,
                    "session": session_vars,
                    "warmup_ms": warmup_times,
                    "measured_ms": times,
                    "rows_returned": n_rows,
                },
                indent=2,
                default=str,
            )
            + "\n"
        )
    finally:
        _set_session(s.conn, original_vars)

    return {
        "variant": variant.label,
        "condition": condition.label,
        "rows_returned": n_rows,
        "first_run_ms": round(first_ms, 3),
        **summarize(times),
        **counters,
        "plan_files": stem,
    }


def run_experiment(spec: ExperimentSpec, out_root: Path, cold_cmd: str | None = None) -> Path:
    settings = load_settings()
    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    out_dir = out_root / spec.name / stamp
    plans_dir = out_dir / "plans"
    plans_dir.mkdir(parents=True)

    session = Session(lambda: open_connection(settings.mysql), cold_cmd)
    rows: list[dict] = []
    builds: dict[str, dict[str, object]] = {}
    try:
        environment = server_variables(session.conn, ENVIRONMENT_VARIABLES)
        _, table_rows = fetch(
            session.conn,
            "SELECT table_name, table_rows FROM information_schema.tables "
            "WHERE table_schema = DATABASE() ORDER BY table_name",
        )
        for variant in spec.variants:
            log.info("Variant: %s", variant.label)
            with ExitStack() as undo:
                builds[variant.label] = _apply_variant(undo, session, variant)
                for condition in spec.conditions:
                    row = _run_cell(session, spec, variant, condition, plans_dir)
                    log.info(
                        "  %-22s median %9.2f ms  (%d rows)",
                        condition.label,
                        row["median_ms"],
                        row["rows_returned"],
                    )
                    rows.append(row)
    finally:
        session.close()

    _write_outputs(spec, out_dir, rows, builds, environment, table_rows, cold_cmd)
    log.info("Results written to %s", out_dir)
    return out_dir


def _write_outputs(
    spec: ExperimentSpec,
    out_dir: Path,
    rows: list[dict],
    builds: dict,
    environment: dict[str, str],
    table_rows: list[tuple],
    cold_cmd: str | None,
) -> None:
    with (out_dir / "summary.csv").open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)

    (out_dir / "environment.json").write_text(
        json.dumps(
            {
                "server": environment,
                "table_rows_estimate": dict(table_rows),
                "variant_changes": builds,
                "repetitions": spec.repetitions,
                "warmup": spec.warmup,
                "cold_cmd": cold_cmd,
                "query": spec.query.sql,
                "params": {k: str(v) for k, v in spec.params.items()},
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    if spec.path:
        (out_dir / "spec.toml").write_text(spec.path.read_text(encoding="utf-8"), encoding="utf-8")

    columns = ["variant", "condition", "rows", "median ms", "first ms", *SUMMARY_COUNTERS]
    table_rows_md = [
        (
            r["variant"],
            r["condition"],
            r["rows_returned"],
            r["median_ms"],
            r["first_run_ms"],
            *(r[c] for c in SUMMARY_COUNTERS),
        )
        for r in rows
    ]
    first_label = "first run after restart" if cold_cmd else "first run"
    summary = [
        f"# {spec.title}\n",
        f"Query `{spec.query.name}`: {spec.query.question}\n",
        f"Server {environment.get('version')}, buffer pool "
        f"{int(environment.get('innodb_buffer_pool_size', 0)) // 2**20} MiB, "
        f"{spec.repetitions} measured runs after {spec.warmup} warm-up; "
        f"`first ms` = {first_label}.\n",
        md_table(columns, table_rows_md, None),
        "Plans for each cell are in `plans/<variant>__<condition>.{tree.txt,json,analyze.txt}`.\n",
    ]
    (out_dir / "summary.md").write_text("\n".join(summary), encoding="utf-8")


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("spec", type=Path, help="experiment spec (TOML)")
    parser.add_argument("--out", type=Path, default=EXPERIMENTS_DIR / "results")
    parser.add_argument(
        "--cold-cmd", help='command before each cell, e.g. "docker compose restart mysql"'
    )
    args = parser.parse_args(argv)
    run_experiment(load_spec(args.spec), args.out, args.cold_cmd)


if __name__ == "__main__":
    main()
