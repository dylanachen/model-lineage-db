"""Load recorded experiment evidence and rerun a condition with the original protocol."""

from __future__ import annotations

import csv
import datetime as dt
import json
import re
import time
import tomllib
from collections.abc import Callable, Iterator
from contextlib import ExitStack, contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from tempfile import TemporaryDirectory

from pymysql.connections import Connection

from modellineage.app.demo import DEMO_SPEC, demo_variant
from modellineage.common.config import EXPERIMENTS_DIR
from modellineage.common.db import fetch, scalar, server_variables
from modellineage.experiments.runner import (
    ENVIRONMENT_VARIABLES,
    Session,
    _apply_variant,
    _run_cell,
)
from modellineage.experiments.spec import (
    Condition,
    ExperimentSpec,
    HistogramDef,
    IndexRef,
    Variant,
    load_spec,
)


@dataclass(frozen=True)
class Experiment:
    name: str
    title: str
    recorded_run: str
    question: str
    watch: str

    @property
    def spec(self) -> ExperimentSpec:
        return load_spec(EXPERIMENTS_DIR / "specs" / f"{self.name}.toml")


EXPERIMENTS = (
    Experiment(
        "e1_task_selectivity",
        "E1 · Task Filters",
        "20261120-172515",
        "When does a task index help, and what does a histogram change?",
        "Rare tasks benefit from a lookup.\n\nHiding an index retains its statistics, so "
        "the histogram may leave equality estimates unchanged.",
    ),
    Experiment(
        "e1_unassigned_selectivity",
        "E1 · Models Without a Task",
        "20261120-172539",
        "Does an index help when most models match?",
        "A scan can beat many index lookups.\n\nThe histogram improves the NULL estimate. "
        "The query returns one row containing the matching model count.",
    ),
    Experiment(
        "e2_filter_order",
        "E2 · Filtering and Ranking",
        "20261116-162926",
        "Which column order helps filter and rank models?",
        "Compare filtering first with reading downloads in order.\n\nCommon and rare "
        "tasks can favor different access paths.",
    ),
    Experiment(
        "e3_derivative_joins",
        "E3 · Counting Derivatives",
        "20261120-174614",
        "Does the parent index help count derivatives across the whole database?",
        "Both designs process the full edge set.\n\nSimilar plans and times do not "
        "establish a consistent speedup.",
    ),
    Experiment(
        "e3_family_traversal",
        "E3 · Following a Model Family",
        "20261120-174708",
        "How does a parent index change recursive family traversal?",
        "Look for targeted parent lookups versus repeated scans.\n\nBoth families use "
        "the same two-generation limit.",
    ),
    Experiment(
        "e4_snapshot_growth",
        "E4 · Download Changes",
        "20261116-203729",
        "Does a date-first index help compare two snapshots?",
        "Date lookups can avoid scanning the full history.\n\nChange in rolling "
        "30-day downloads is not downloads accumulated between the dates.",
    ),
    Experiment(
        "e4_snapshot_leaderboard",
        "E4 · Historical Rankings",
        "20261116-203747",
        "Does a date-first index help rank one snapshot?",
        "The date lookup reduces the rows read, but ranking still needs a sort.\n\n"
        "The history covers a tracked cohort, not the entire Hub.",
    ),
    Experiment(
        "e5_external_sort",
        "E5 · Sorting and Pagination",
        "20261120-180240",
        "How do sort memory and an ordering index affect pagination?",
        "The ordering index helps the first page. MySQL may choose a scan for a deep "
        "page.\n\nSort merge passes reveal merge work even when disk temp tables are zero.",
    ),
)


@dataclass
class DesignResult:
    summary: dict
    tree: str
    analyze: str
    plan: dict
    timings: dict = field(default_factory=dict)
    changes: dict = field(default_factory=dict)

    @property
    def label(self) -> str:
        return self.summary["variant"]


@dataclass
class ComparisonResult:
    designs: list[DesignResult]
    source: str
    environment: dict
    columns: list[str] = field(default_factory=list)
    rows: list[tuple] = field(default_factory=list)
    verified: bool = False


def read_design(directory: Path, summary: dict, changes: dict) -> DesignResult:
    stem = summary["plan_files"]
    if Path(stem).name != stem:
        raise ValueError("Invalid plan filename in experiment summary.")
    plans = directory / "plans"
    timing_path = plans / f"{stem}.timings.json"
    return DesignResult(
        summary,
        (plans / f"{stem}.tree.txt").read_text(),
        (plans / f"{stem}.analyze.txt").read_text(),
        json.loads((plans / f"{stem}.json").read_text()),
        json.loads(timing_path.read_text()) if timing_path.exists() else {},
        changes,
    )


def _sql_spacing(sql: str) -> str:
    """Collapse horizontal spacing outside quoted SQL values and identifiers."""
    return re.sub(
        r"'(?:''|\\.|[^'\\])*'|\"(?:\"\"|\\.|[^\"\\])*\"|`(?:``|[^`])*`|[ \t]+",
        lambda match: match[0] if match[0][0] in "'\"`" else " ",
        sql.strip(),
    )


def recorded_comparison(experiment: Experiment, condition: Condition) -> ComparisonResult:
    directory = EXPERIMENTS_DIR / "results" / experiment.name / experiment.recorded_run
    environment = json.loads((directory / "environment.json").read_text())
    spec = experiment.spec
    if tomllib.loads((directory / "spec.toml").read_text()) != tomllib.loads(spec.path.read_text()):
        raise ValueError("The current experiment differs from its recorded specification.")
    if _sql_spacing(environment["query"]) != _sql_spacing(spec.query.sql):
        raise ValueError("The recorded SQL differs from the current query.")
    with (directory / "summary.csv").open(newline="") as handle:
        summaries = [row for row in csv.DictReader(handle) if row["condition"] == condition.label]
    if [row["variant"] for row in summaries] != [variant.label for variant in spec.variants]:
        raise ValueError("The recorded comparison is incomplete or out of order.")
    for row in summaries:
        for key in row.keys() - {"variant", "condition", "plan_files"}:
            row[key] = float(row[key]) if key.endswith("_ms") else int(row[key])
    designs = [
        read_design(directory, row, environment["variant_changes"].get(row["variant"], {}))
        for row in summaries
    ]
    result = ComparisonResult(designs, f"Recorded Run · {experiment.recorded_run}", environment)
    validation = directory / "validation.json"
    if validation.exists():
        cells = json.loads(validation.read_text()).get("cells", [])
        answers = [
            cell for cell in cells if cell.get("condition") == condition.label and "rows" in cell
        ]
        if answers and all(cell.get("matched_reference") for cell in answers):
            result.columns = answers[0]["columns"]
            result.rows = [tuple(row) for row in answers[0]["rows"]]
    return result


class CheckedSession(Session):
    """Check complete, ordered answers after each warm-up and measured fetch."""

    def __init__(self, open_conn: Callable[[], Connection]) -> None:
        super().__init__(open_conn, None)
        self.answer: tuple[list[str], list[tuple]] | None = None

    def timed_run(self, sql: str, params: dict) -> tuple[float, int]:
        started = time.perf_counter()
        answer = fetch(self.conn, sql, params)
        elapsed = (time.perf_counter() - started) * 1000
        if self.answer is None:
            self.answer = answer
        elif answer != self.answer:
            raise RuntimeError("Query results changed between runs. The comparison was stopped.")
        return elapsed, len(answer[1])


LOCK_NAME = "modellineage.experiment"


@contextmanager
def comparison_baseline(session: Session) -> Iterator[None]:
    """Exclude demo indexes, reject other experiments, and restore visibility and histograms."""
    conn = session.conn
    if scalar(conn, "SELECT GET_LOCK(%s, 0)", (LOCK_NAME,)) != 1:
        raise RuntimeError("Another comparison is running. Try again when it finishes.")
    try:
        _, indexes = fetch(
            conn,
            "SELECT table_name, index_name, MAX(is_visible) "
            "FROM information_schema.statistics WHERE table_schema = DATABASE() "
            "AND table_name IN ('model', 'model_snapshot', 'model_lineage', 'task') "
            "AND index_name <> 'PRIMARY' GROUP BY table_name, index_name",
        )
        demo = {IndexRef(i.table, i.name) for i in demo_variant(load_spec(DEMO_SPEC)).indexes}
        expected = {
            ("model", "uk_model_hub_id"),
            ("model", "fk_model_author"),
            ("model", "fk_model_task"),
            ("model", "fk_model_library"),
            ("model", "fk_model_license"),
            ("model_lineage", "fk_ml_parent"),
            ("task", "uk_task_name"),
        }
        present = {(table, name) for table, name, _ in indexes if IndexRef(table, name) not in demo}
        if present != expected:
            raise RuntimeError("Restore the baseline indexes before running a comparison.")
        hidden = []
        for table, name, visible in indexes:
            ref = IndexRef(table, name)
            if ref in demo:
                if visible == "YES":
                    hidden.append(ref)
            elif visible != "YES":
                raise RuntimeError(f"Restore the baseline index {table}.{name} before running.")
        _, histograms = fetch(
            conn,
            "SELECT TABLE_NAME, COLUMN_NAME FROM "
            "information_schema.column_statistics WHERE SCHEMA_NAME = DATABASE()",
        )
        if any(tuple(row) != ("model", "task_id") for row in histograms):
            raise RuntimeError("Remove unrelated histograms before running a comparison.")
        baseline = Variant(
            "comparison baseline",
            invisible=tuple(hidden),
            histograms=(HistogramDef("model", "task_id", 0),),
        )
        with ExitStack() as undo:
            _apply_variant(undo, session, baseline)
            yield
    finally:
        scalar(conn, "SELECT RELEASE_LOCK(%s)", (LOCK_NAME,))


def live_comparison(
    experiment: Experiment,
    condition: Condition,
    open_conn: Callable[[], Connection],
    progress: Callable[[str], None] = lambda message: None,
) -> ComparisonResult:
    """Run one condition using the spec's setup, counters, plans, and cleanup."""
    spec = experiment.spec
    started = dt.datetime.now(dt.UTC).strftime("%Y-%m-%d %H:%M:%S UTC")
    session = CheckedSession(open_conn)
    designs = []
    try:
        with comparison_baseline(session), TemporaryDirectory(prefix="modellineage-") as temp:
            directory = Path(temp)
            (directory / "plans").mkdir()
            environment = {
                "server": server_variables(session.conn, ENVIRONMENT_VARIABLES),
                "repetitions": spec.repetitions,
                "warmup": spec.warmup,
            }
            for variant in spec.variants:
                progress(f"Preparing and Measuring: {variant.label}")
                with ExitStack() as undo:
                    changes = _apply_variant(undo, session, variant)
                    summary = _run_cell(session, spec, variant, condition, directory / "plans")
                    designs.append(read_design(directory, summary, changes))
    finally:
        session.close()
    columns, rows = session.answer or ([], [])
    return ComparisonResult(designs, f"Live Run · {started}", environment, columns, rows, True)
