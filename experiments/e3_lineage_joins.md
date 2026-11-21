# E3: lineage joins and family traversal

E3 tests the parent-lineage index under two workloads. Q2 aggregates every direct lineage
edge before selecting the top 20 parents. Q3 expands one model family to a fixed depth.
Separate specs keep these different questions distinct. The SQL is unchanged between index
variants, and no join algorithm is forced.

## Setup

- MySQL 8.4.11, InnoDB; 512 MiB buffer pool, 256 KiB sort and join buffers.
- Exact population: 3,102,720 models and 887,410 lineage edges, forming 81,612 parent groups.
- Baseline lineage indexes: primary key `(child_model_id, parent_model_id)` and the existing
  parent FK index. The secondary index carries the primary key and covers both edge IDs.
- Variants: `fk_ml_parent` visible or invisible. Model primary keys and all other indexes
  remain available. No index is added or removed.
- Seven measured executions after one warm-up per cell; a second pass reverses variant and
  condition order. Every execution is limited to 60 seconds through a session setting.
- Q3 uses the same two-generation bound for both families. This isolates family size from
  traversal depth; the workload query's usual six-generation default is unchanged.

| Root | Direct children | Additional models at generation two | Total, including root |
|---|---:|---:|---:|
| google/bert_uncased_L-2_H-128_A-2 | 137 | 6 | 144 |
| black-forest-labs/FLUX.1-dev | 43,410 | 252 | 43,663 |

## Timings

Primary-pass medians in milliseconds:

| Workload | Parent index visible | Parent index invisible |
|---|---:|---:|
| Q2: global derivative ranking | 1,623.972 | 1,643.729 |
| Q3: small family | 0.652 | 93.039 |
| Q3: large family | 137.655 | 408.658 |

Reverse-order confirmation medians:

| Workload | Parent index visible | Parent index invisible |
|---|---:|---:|
| Q2: global derivative ranking | 1,292.320 | 1,608.740 |
| Q3: small family | 0.606 | 92.008 |
| Q3: large family | 137.716 | 407.936 |

The parent index makes the small-family traversal about 143 times faster in the primary
pass and the large family about 2.97 times faster. Both effects persist in reverse order.
Q2's primary medians differ by only 1.2%; its visible-index standard deviation is 43.269 ms,
larger than that difference. The confirmation has a larger gap. These runs establish the
chosen access paths, but do not establish a stable Q2 speedup ratio across cache states.

## Q2: both designs use nested-loop joins

With the parent index visible, MySQL scans it in parent order, then looks up each parent and
child through the model primary key. With it hidden, MySQL scans the lineage primary key
in child order and retains both model lookups. Each plan processes all 887,410 edges.

Hiding the parent index changes edge order and locality rather than removing those indexed
model lookups. The measured plans use nested-loop joins under both designs; this workload
does not demonstrate a switch to a hash join. Both create an aggregation temporary table
for 81,612 groups and perform a top-20 sort. Counters record one internal disk temporary
table, 20 sorted rows, and zero sort merge passes in each design.

Q2 records substantial buffer-pool misses even after warm-up. In the counted executions,
the visible-index design records 164,980 misses and the hidden-index design 33,142. These
counts describe one execution each, while timings are medians of seven. The different scan
orders and cache history limit conclusions about a small timing difference. Repeated warm
execution does not imply that the whole working set fits in memory.

## Q3: targeted lookups versus repeated scans

With the parent index visible, the recursive member uses an index nested-loop join. It
looks up outgoing edges for the root and its direct children: 138 parent lookups for the
small family and 43,411 for the large one. The counted executions visit 143 and 43,665 edge
entries, respectively.

When the parent index is hidden, the recursive member uses an inner hash join. It builds a
hash from the current frontier and scans the covering lineage primary key. ANALYZE shows
two full scans of 887,410 edges for each family. The final iteration has no expandable
frontier because the depth bound has been reached.

This work also appears in `Handler_read_next = 1,774,820`. That counter describes full index
scans here, so interpreting every `Handler_read_next` increment as a selective lookup would
be misleading. The plan identifies which access method produced the reads.

The small family suffers most from the scans because it needs very few edges. The large
family also saves work with the parent index, while retaining the cost of materializing,
grouping, sorting, and returning 43,663 models. All four counted Q3 executions record zero
buffer-pool misses; the observed benefit includes avoiding unrelated cached edge reads.

The large family materializes 43,666 path rows and reduces them to 43,663 distinct models.
The path guard prevents revisits within one path; final grouping deduplicates models reached
through different paths and retains their shortest depth. The recursive CTE estimate is
about 16 rows for both families, far below their actual sizes. These are weak cardinality
estimates for this skewed graph, not incorrect answer counts.

Both large-family variants record three sort merge passes at the 256 KiB sort buffer size,
even though `Created_tmp_disk_tables` is zero. Merge passes concern temporary sort files;
the disk-table counter measures internal temporary tables. These counters do not establish
that the hash join spilled. See the MySQL documentation for
[sort processing](https://dev.mysql.com/doc/refman/8.4/en/order-by-optimization.html) and
[status counters](https://dev.mysql.com/doc/refman/8.4/en/server-status-variables.html).

## Validation and limits

Ten correctness checks matched independent Python results from the saved CSVs. Direct
edge counts were grouped by parent and child derivation, and family reach was computed
with breadth-first traversal. Checks included the complete 81,612-parent ranking under
both index designs, both complete families, and missing roots. Ordered result digests
matched the independently computed digests. Fixture tests also exercise merges and cycles
with the parent index hidden.

Individual warm-up and measured timings are saved beside each plan. Every summary statistic
was recomputed from these measurements. Confirmation files retain their raw repetitions too.
The runner's timings include client execution and fetching; ANALYZE plans are separate,
instrumented server executions. Their elapsed times need not equal the summary medians.

Both specs restored the original index definitions and visibility, left no histograms, and
preserved exact model and edge counts. No tests or app queries ran concurrently with the
measurements. Results describe two selected families at depth two in one Docker environment;
they do not establish performance for every family, deeper traversal, or cold caches.

## Reproduction and saved evidence

```bash
make experiment SPEC=experiments/specs/e3_derivative_joins.toml
make experiment SPEC=experiments/specs/e3_family_traversal.toml
```

- Q2: [spec](specs/e3_derivative_joins.toml),
  [summary](results/e3_derivative_joins/20261120-174614/summary.md),
  [validation](results/e3_derivative_joins/20261120-174614/validation.json),
  [confirmation](results/e3_derivative_joins/20261120-174614/confirmation.json).
- Q3: [spec](specs/e3_family_traversal.toml),
  [summary](results/e3_family_traversal/20261120-174708/summary.md),
  [validation](results/e3_family_traversal/20261120-174708/validation.json),
  [confirmation](results/e3_family_traversal/20261120-174708/confirmation.json).

Each result directory also contains the exact SQL, server settings, counters, source hashes,
TREE/JSON/ANALYZE plans, and per-cell `timings.json` files.
