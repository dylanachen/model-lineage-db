# E1: Task Selectivity

E1 counts models and sums downloads for common, rare, and missing tasks. Removing Q1's
sorting and limit isolates filtering. The sum requires model rows beyond the task index.

MySQL 8.4.11 held 3,102,720 models with a 512 MiB buffer pool. Each design ran seven times
after one warm-up. The existing `fk_model_task` index was visible, invisible, or invisible
with a task histogram. A separate query handled `task_id IS NULL`.

## Results

Medians in milliseconds:

| Filter | Matching Models | Index Visible | Index Invisible | Invisible With Histogram |
|---|---:|---:|---:|---:|
| text-generation | 416,124 | 252.098 | 299.394 | 299.566 |
| graph-ml | 202 | 0.323 | 290.499 | 288.785 |
| No task | 2,038,532 | 849.274 | 306.876 | 288.178 |

Independent CSV aggregates matched all nine answers. Each query returns one aggregate row;
matching-model counts are values inside that row, not the number of returned rows.

The rare-task lookup is about 899 times faster than scanning. For text-generation, the
index helps only modestly. For the missing-task majority, the chosen index lookup is
about 2.77 times slower than scanning. An available index can be a poor choice when most
rows match. Hidden-index plans scan all models and record 3,102,721 table-scan reads.

## Estimates and Histograms

Estimated matching rows, compared with exact counts:

| Filter | Actual | Index Visible | Index Invisible | Invisible With Histogram |
|---|---:|---:|---:|---:|
| text-generation | 416,124 | 837,246 | 74,197 | 74,197 |
| graph-ml | 202 | 202 | 74,197 | 74,197 |
| No task | 2,038,532 | 1,558,146 | 311,629 | 2,048,311 |

The 64-bucket requests produced 55 singleton buckets from an 11.46% sample. The
three-model `table-to-text` task was absent. The histogram improves the NULL estimate to
within 0.48%, and optimizer traces show histogram selectivity for that predicate.

Equality estimates stay uniform with the index hidden. Direct task-ID predicates give
the same estimates as the task join; traces do not show histogram selectivity for them.
The invisible FK index retains statistics, so this is not equivalent to removing all
index metadata. See the [MySQL statistics documentation](https://dev.mysql.com/doc/refman/8.4/en/optimizer-statistics.html).

## Checks and Limits

A reverse-order confirmation matched fresh CSV aggregates and preserved both large effects:
rare-task lookups help, while the majority NULL lookup is slower than scanning. The small
difference between the two NULL scans shrank from about 6% to 1.2%. Their access paths and
row counts are identical, so these runs do not isolate a runtime benefit from the histogram.

Histogram setup took about 4.3 seconds, outside query timing. Index definitions, visibility,
histogram absence, and model count were unchanged after cleanup. These are local warm-run
measurements; cache state and sequential design order still affect timings.

## Reproduce and Inspect

```bash
make experiment SPEC=experiments/specs/e1_task_selectivity.toml
make experiment SPEC=experiments/specs/e1_unassigned_selectivity.toml
```

- Task filters: [summary](results/e1_task_selectivity/20261120-172515/summary.md),
  [validation](results/e1_task_selectivity/20261120-172515/validation.json),
  [optimizer controls](results/e1_task_selectivity/20261120-172515/optimizer_diagnostics.json),
  [confirmation and raw timings](results/e1_task_selectivity/20261120-172515/audit.json).
- Missing tasks: [summary](results/e1_unassigned_selectivity/20261120-172539/summary.md),
  [validation](results/e1_unassigned_selectivity/20261120-172539/validation.json),
  [confirmation and raw timings](results/e1_unassigned_selectivity/20261120-172539/audit.json).

Each result directory also contains plans, counters, settings, and histogram contents.
