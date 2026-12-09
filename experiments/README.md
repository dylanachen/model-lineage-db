# Experiments

Each experiment is a TOML spec in `specs/` that runs one annotated SQL query under several
**variants** (physical designs) and **conditions** (workload parameters). Workload queries
are in `sql/queries/`; filter-only experiment queries are in `sql/experiments/`.

## Read the Saved Results

The completed workload covers eight specs, 15 scenarios, and 41 design/scenario cells.
The app displays the same evidence on **Index Comparisons** without requiring MySQL.

| Family | Question | Results |
|---|---|---|
| E1 | When does a task index help, and how do statistics affect estimates? | [Selectivity analysis](e1_selectivity.md) |
| E2 | How does index column order affect filtering and ranking? | [November 16 summary and plans](results/e2_filter_order/20261116-162926/summary.md) |
| E3 | How does parent indexing affect aggregation and family traversal? | [Join analysis](e3_lineage_joins.md) |
| E4 | How does date-first indexing affect historical queries? | [Snapshot analysis](e4_snapshot_key_order.md) |
| E5 | When can an ordering index avoid sorting, and when does sorting spill? | [Sorting analysis](e5_leaderboard_sorting.md) |

The [data and validation evidence](../docs/evidence/README.md) records the database counts,
input fingerprints, and separate full-data query checks.

## Run Experiments

```bash
.venv/bin/lineage-experiment experiments/specs/e2_filter_order.toml
.venv/bin/lineage-experiment experiments/specs/e2_filter_order.toml --cold-cmd "docker compose restart mysql"
```

E4 compares snapshot key order with Q7 and Q8:

```bash
.venv/bin/lineage-experiment experiments/specs/e4_snapshot_growth.toml
.venv/bin/lineage-experiment experiments/specs/e4_snapshot_leaderboard.toml
```

See [E4 findings](e4_snapshot_key_order.md) for the measured results and plan explanations.

E1 isolates filtering from Q1's ranking and compares the task index with a histogram:

```bash
.venv/bin/lineage-experiment experiments/specs/e1_task_selectivity.toml
.venv/bin/lineage-experiment experiments/specs/e1_unassigned_selectivity.toml
```

See [E1 findings](e1_selectivity.md) for filter counts, timings, and histogram limitations.

E3 compares the parent-lineage index for Q2's aggregate and Q3's two-generation families:

```bash
.venv/bin/lineage-experiment experiments/specs/e3_derivative_joins.toml
.venv/bin/lineage-experiment experiments/specs/e3_family_traversal.toml
```

See [E3 findings](e3_lineage_joins.md) for the observed join choices and family-size effects.

E5 compares first and deep leaderboard pages under three sort buffers and an ordering index:

```bash
.venv/bin/lineage-experiment experiments/specs/e5_external_sort.toml
```

See [E5 findings](e5_leaderboard_sorting.md) for timings, optimizer traces, and index costs.

## Spec format

```toml
name = "e2_filter_order"                        # results folder name (identifier)
title = "E2: ..."                               # heading in summary.md
query = "sql/queries/q01_top_models_for_task.sql"
repetitions = 7                                 # measured runs per cell (median reported)
warmup = 1                                      # unmeasured runs first (the first run is recorded as `first ms`)

[params]                                        # defaults for every cell (override query defaults)
k = 20

[session]                                       # session variables for every cell (optional)
# sort_buffer_size = 262144

[[conditions]]                                  # workload conditions (default: one "default" condition)
label = "rare task"
params = { task = "tabular-regression" }

[[variants]]                                    # physical designs (default: one "baseline")
label = "INDEX(task_id, downloads_30d)"
indexes   = [{ table = "model", name = "ix_e2_task_dl", columns = "task_id, downloads_30d" }]
invisible = [{ table = "model", name = "some_existing_index" }]   # hidden during this variant only
histograms = [{ table = "model", column = "task_id", buckets = 64 }]
session   = { sort_buffer_size = 32768 }        # per-variant session overrides
query     = "sql/queries/q01_with_hint.sql"     # optional alternative query (e.g. optimizer hints)
```

The runner applies a variant's indexes and histograms before the cells run and restores them
afterwards, including on failure. It refuses to create an index whose name already exists.
Histogram bucket counts range from 1 to 1024; `buckets = 0` temporarily removes a histogram.
The previous distribution is saved and imported afterwards, or a newly created histogram is
dropped. MySQL refreshes the update timestamp on import; the saved distribution and settings
are restored. Histogram setup times and before/during contents are in `environment.json`.

## Output

`results/<name>/<timestamp>/`

| File | Contents |
|---|---|
| `summary.md` | one row per cell: rows returned, median and first-run ms, key counters |
| `summary.csv` | every timing statistic and counter, for plotting |
| `plans/<variant>__<condition>.tree.txt` | `EXPLAIN FORMAT=TREE` |
| `plans/<variant>__<condition>.json` | `EXPLAIN FORMAT=JSON` (cost estimates) |
| `plans/<variant>__<condition>.analyze.txt` | `EXPLAIN ANALYZE` (actual timings and rows) |
| `plans/<variant>__<condition>.timings.json` | individual warm-up and measured timings, bound parameters, and session overrides |
| `environment.json` | server version and settings, table-row estimates, index build times |
| `spec.toml` | copy of the spec that produced the run |

Results are small text files and are committed: they are the evidence for the report.
New runs retain individual timings so summary statistics can be recomputed. Older result
directories may contain summaries only; E1 includes a separate confirmation with raw timings.
E5 also includes per-cell `trace.json` files from separate diagnostic executions; these are
collected outside timed runs. Experiment-specific validation and confirmation files retain
answer checks and reverse-order measurements.

## Measurement notes

* Counters come from one measured run: `Handler_read_*` (index vs. scan access),
  `Sort_rows` / `Sort_merge_passes` (sorting, external merge passes), `Created_tmp_disk_tables`,
  and `Innodb_buffer_pool_reads` (reads that missed the buffer pool, i.e. physical I/O).
  The overhead of reading the counters themselves is measured once and subtracted.
* Warm timings are medians after warm-up. `--cold-cmd` runs a command before each cell, such as
  restarting MySQL. A restart does not establish that the buffer pool or operating-system cache
  is empty; record those cache conditions separately when interpreting first-run timings.
* `warmup = 0` skips unmeasured runs. The first measured run supplies both `first ms` and the
  counters, and its timing is included in the summary statistics. With warm-up enabled,
  `first ms` is the first warm-up run and is excluded from those statistics.
* Buffer-pool counters are global, so avoid other database activity while an experiment runs.

Ranked queries use entity IDs to break ties so results are stable across index variants.
Older result directories preserve the SQL used at the time of those runs.

The [November 16 E2 run](results/e2_filter_order/20261116-162926/summary.md) includes this
tie-breaker. The task-first downloads index avoids sorting; for the reversed index, MySQL
chooses the task FK index and an explicit sort. Compare runs using their recorded SQL and plans.
