# Experiments

Each TOML spec runs a query under several designs and workload conditions. The final
results cover eight specs, 15 scenarios, and 41 design/scenario cells. **Index Comparisons**
in the app displays the same saved evidence without requiring MySQL.

| Family | Question | Results |
|---|---|---|
| E1 | When does a task index help, and how do statistics affect estimates? | [Selectivity](e1_selectivity.md) |
| E2 | How does index column order affect filtering and ranking? | [Summary and plans](results/e2_filter_order/20261116-162926/summary.md) |
| E3 | How does parent indexing affect aggregation and family traversal? | [Lineage joins](e3_lineage_joins.md) |
| E4 | How does date-first indexing affect historical queries? | [Snapshot access](e4_snapshot_key_order.md) |
| E5 | When can an index avoid sorting, and when does sorting spill? | [Sorting](e5_leaderboard_sorting.md) |

## Run an Experiment

Start with the loaded database and stop other queries before measuring:

```bash
make experiment SPEC=experiments/specs/e2_filter_order.toml
```

Choose another file in [specs/](specs/) to run a different experiment. Workload SQL is in
[sql/queries/](../sql/queries/); E1's filter-only SQL is in [sql/experiments/](../sql/experiments/).

## Spec Format

```toml
name = "e2_filter_order"
title = "Filtering and ranking"
query = "sql/queries/q01_top_models_for_task.sql"
repetitions = 7
warmup = 1

[params]
since = "2024-01-01"
k = 20

[[conditions]]
label = "common task"
params = { task = "text-generation" }

[[variants]]
label = "baseline"

[[variants]]
label = "task and downloads index"
indexes = [{ table = "model", name = "ix_e2_task_dl", columns = "task_id, downloads_30d" }]
```

Variants can also hide existing indexes (`invisible`), set histograms (`histograms`),
override session variables (`session`), or select alternative SQL (`query`). The runner
restores changes after success or failure and refuses to create an index with an existing
name. Histogram requests accept 1–1024 buckets; zero temporarily removes a histogram.
Restoring a saved histogram preserves its distribution but refreshes its MySQL timestamp.

## Saved Files

Each run writes to `results/<name>/<timestamp>/`:

| File | Contents |
|---|---|
| `summary.md`, `summary.csv` | Returned rows, timing statistics, and work counters per cell |
| `plans/*.tree.txt` | Estimated access paths from EXPLAIN FORMAT=TREE |
| `plans/*.json` | EXPLAIN FORMAT=JSON estimates |
| `plans/*.analyze.txt` | Actual rows, loops, and timings from EXPLAIN ANALYZE |
| `plans/*.timings.json` | Individual warm-up and measured timings, where retained |
| `environment.json` | Server settings, row estimates, and setup costs |
| `spec.toml` | The spec used for the run |

Validation and confirmation files retain answer checks and reverse-order measurements.
E1's confirmations include raw timings; E5 also saves optimizer traces from separate,
untimed executions. Some earlier runs retain timing summaries rather than individual runs.
Saved bundles preserve the SQL and source hashes used when measured, including their
original formatting.

## Reading the Measurements

- Medians use measured executions after warm-up. Timings include client execution and
  fetching; setup, answer checks, and plan collection happen outside those timings.
- `first ms` is the first warm-up execution when warm-up is enabled. With `warmup = 0`,
  it is the first measured execution and is included in the statistics.
- Counters describe one execution per cell, rather than the median execution. Handler
  counters show reads; sort counters show sorting and merge work. Buffer-pool misses
  record physical reads and are global, so concurrent activity can affect them.
- Repeated warm runs do not imply that the database fits in memory. The CLI's `--cold-cmd`
  can restart MySQL before a cell, but a restart alone does not establish an empty cache.
- Ranked queries use entity IDs to break ties. Compare plans and ordered answers as well
  as timing; an index can be available without being selected.

In E2, the task-first downloads index avoids sorting. For the reversed index, MySQL chooses
the task foreign-key index and an explicit sort. The summary links to the recorded evidence
for the final November 16 run.

The [evidence guide](../docs/evidence/README.md) covers data validation and input provenance.
