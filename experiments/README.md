# Experiments (phase 5)

Each experiment is a TOML spec in `specs/` that runs one workload query from `sql/queries/`
under several **variants** (physical designs) and **conditions** (workload parameters).

```bash
lineage-experiment experiments/specs/e2_filter_order.toml
lineage-experiment experiments/specs/e2_filter_order.toml --cold-cmd "docker compose restart mysql"
```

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
session   = { sort_buffer_size = 32768 }        # per-variant session overrides
query     = "sql/queries/q01_with_hint.sql"     # optional alternative query (e.g. optimizer hints)
```

The runner creates a variant's indexes and hides its `invisible` indexes before the cells run,
and always restores both afterwards. It refuses to create an index whose name already exists.

## Output

`results/<name>/<timestamp>/`

| File | Contents |
|---|---|
| `summary.md` | one row per cell: rows returned, median and first-run ms, key counters |
| `summary.csv` | every timing statistic and counter, for plotting |
| `plans/<variant>__<condition>.tree.txt` | `EXPLAIN FORMAT=TREE` |
| `plans/<variant>__<condition>.json` | `EXPLAIN FORMAT=JSON` (cost estimates) |
| `plans/<variant>__<condition>.analyze.txt` | `EXPLAIN ANALYZE` (actual timings and rows) |
| `environment.json` | server version and settings, table sizes, index build times |
| `spec.toml` | copy of the spec that produced the run |

Results are small text files and are committed: they are the evidence for the report.

## Measurement notes

* Counters come from one measured run: `Handler_read_*` (index vs. scan access),
  `Sort_rows` / `Sort_merge_passes` (sorting, external merge passes), `Created_tmp_disk_tables`,
  and `Innodb_buffer_pool_reads` (reads that missed the buffer pool, i.e. physical I/O).
  The overhead of reading the counters themselves is measured once and subtracted.
* Warm timings are medians after warm-up. For cold-cache timings, pass `--cold-cmd`; the server
  is restarted before each cell and `first ms` becomes the cold run.
* Buffer-pool counters are global, so avoid other database activity while an experiment runs.
