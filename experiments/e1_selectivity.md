# E1: task selectivity

E1 isolates filtering from Q1's date condition, sorting, and limit. The task query counts
models for one task and sums their 30-day downloads. The sum requires model rows beyond the
task index, while aggregation keeps result transfer to one row. A separate query handles
`task_id IS NULL`, which Q1's inner task join excludes.

## Setup and correctness

- MySQL 8.4.11, InnoDB, 512 MiB buffer pool; 3,102,720 models.
- Baseline task index: the existing `fk_model_task (task_id)` foreign-key index.
- Three variants: index visible, index invisible, and index invisible with a task histogram.
- Seven measured runs after one warm-up for each of the nine cells.
- Histogram request: 64 buckets. Both measured histograms sampled 11.46% of the data and
  produced 55 singleton buckets. The three-model `table-to-text` task was absent from both
  samples. The histogram also stores the NULL fraction.

Independent aggregates of the saved CSVs matched all nine cells:

| Filter | Matching models | Share of all models | Sum of 30-day downloads |
|---|---:|---:|---:|
| text-generation | 416,124 | 13.4116% | 542,521,783 |
| graph-ml | 202 | 0.00651% | 22,399 |
| No task | 2,038,532 | 65.7014% | 380,529,649 |

The summaries report one returned row per cell because each query is an aggregate. The
matching model counts above are the values within that row. Validation files retain those
answers, parameters, result digests, code/query/spec hashes, and baseline-restoration checks.

## Timings

Medians in milliseconds:

| Filter | Index visible | Index invisible | Invisible with histogram |
|---|---:|---:|---:|
| text-generation | 252.098 | 299.394 | 299.566 |
| graph-ml | 0.323 | 290.499 | 288.785 |
| No task | 849.274 | 306.876 | 288.178 |

The rare task benefits most: the indexed query reads 202 matching entries, about 899 times
faster than the scan without a histogram. For text-generation, the index reads 416,124
entries and improves the median by about 1.19 times. Hiding the index makes both filters
scan all 3.1 million models; their runtimes become similar despite very different answers.

For unassigned models, MySQL chooses the task index when it is visible. That lookup visits
2,038,532 entries and is about 2.77 times slower than the scan without a histogram. An
available index does not guarantee the fastest plan for a filter matching most of the table.
We retain that observed choice as part of the experiment.

The plans and counters agree: visible variants use `fk_model_task` lookups; hidden variants
use table scans and record `Handler_read_rnd_next = 3,102,721`. Every cell records zero sort
rows and merge passes, so sorting does not explain these differences.

## Estimates and histogram behavior

Estimated matching rows from the JSON plans, alongside exact counts:

| Filter | Actual | Index visible | Index invisible | Invisible with histogram |
|---|---:|---:|---:|---:|
| text-generation | 416,124 | 837,246 | 74,197 | 74,197 |
| graph-ml | 202 | 202 | 74,197 | 74,197 |
| No task | 2,038,532 | 1,558,146 | 311,629 | 2,048,311 |

The histogram improves the NULL estimate to within 0.48% of the exact count. The optimizer
trace explicitly records histogram selectivity for `IS NULL`.

Equality estimates stay at 2.38% with the index hidden, even when a histogram exists. This is
consistent with a uniform estimate from the retained task index's estimated cardinality of
42. Direct predicates on task IDs 10 and 36 produce the same estimates as the task join.
Their optimizer traces show a filtering effect of 0.0238095 and no histogram selectivity.
These controls establish the observed behavior; they do not isolate every internal costing
decision. The histogram's presence alone does not establish that a predicate used it.

The [MySQL statistics documentation](https://dev.mysql.com/doc/refman/8.4/en/optimizer-statistics.html)
describes histograms as primarily useful for nonindexed columns and gives range estimates
priority when applicable. Here the FK index remains physically present while invisible,
preserving the project's baseline. We do not treat invisibility as removal of all index
metadata or claim that the histogram improved equality estimates.

All histogram variants still scan the table. The NULL median with a histogram is about 6%
lower than without one, but the access path and number of scanned rows are unchanged.
Histogram setup reads data, and variants run sequentially, so cache and run-order effects
remain possible. These measurements support the large index-versus-scan differences;
they do not isolate a runtime benefit from histogram estimates alone.

## Review and confirmation

A confirmation pass reversed both variant and condition order, checked every answer against
fresh CSV aggregates, and retained all seven individual timings per cell. Its medians were:

| Filter | Index visible | Index invisible | Invisible with histogram |
|---|---:|---:|---:|
| text-generation | 256.083 | 310.233 | 308.245 |
| graph-ml | 0.302 | 302.373 | 301.867 |
| No task | 865.325 | 313.638 | 309.872 |

The main findings persist in reverse order: the rare-task lookup is much faster, and the
majority NULL lookup is slower than scanning. The difference between the two NULL scans
shrinks from about 6% to 1.2%, reinforcing the limit on attributing a runtime benefit to the
histogram. Original runs retain timing summaries; confirmation files retain individual
timings so their medians can be recomputed.

Validation answer digests use the numeric rows saved in the file, with the JSON encoding
specified there. The review corrected an earlier encoding mismatch in which decimal totals
were hashed as strings while saved as numbers. The answers themselves were unchanged.

## Costs, restoration, and reproduction

Histogram setup took 4.284 seconds in the task run and 4.269 seconds in the NULL run. These
costs are outside query timings. No secondary index was added. Invisible indexes remain
stored and maintained; this experiment measures access-path availability rather than the
storage or write savings of dropping an index.

Index definitions and visibility, histogram absence, and the exact model count were unchanged
after each run. The runner also supports restoring an existing histogram's distribution and
settings; MySQL refreshes its update timestamp on import. Fixture tests cover successful
runs, setup failures, query failures, and initially present or absent histograms.

These are repeated warm runs on one local Docker environment. Buffer-pool misses still occur
because the database exceeds the configured pool; the first execution is not a cold-cache
measurement. No tests or app queries ran concurrently with the measurements.

```bash
make experiment SPEC=experiments/specs/e1_task_selectivity.toml
make experiment SPEC=experiments/specs/e1_unassigned_selectivity.toml
```

Saved evidence:

- [Task spec](specs/e1_task_selectivity.toml),
  [summary](results/e1_task_selectivity/20261120-172515/summary.md),
  [validation](results/e1_task_selectivity/20261120-172515/validation.json), and
  [optimizer controls](results/e1_task_selectivity/20261120-172515/optimizer_diagnostics.json).
  The [reverse-order confirmation](results/e1_task_selectivity/20261120-172515/audit.json)
  includes raw timings and its query plans.
- [Unassigned-task spec](specs/e1_unassigned_selectivity.toml),
  [summary](results/e1_unassigned_selectivity/20261120-172539/summary.md), and
  [validation](results/e1_unassigned_selectivity/20261120-172539/validation.json), and
  [reverse-order confirmation](results/e1_unassigned_selectivity/20261120-172539/audit.json).

Each result directory contains TREE, JSON, and ANALYZE plans, session counters, server
settings, and the histogram contents used during its run.
