# E3: Lineage Joins and Family Traversal

E3 compares the existing parent-lineage index when visible and invisible. Q2 ranks parents
across all 887,410 edges. Q3 follows one family for two generations, keeping depth fixed
while changing family size. The SQL stays the same; no join algorithm is forced.

Both specs use MySQL 8.4.11, a 512 MiB buffer pool, and 256 KiB sort and join buffers.
Each design has one warm-up and seven measured executions, with a 60-second query limit.
No index is added: the primary key and all other indexes remain available.

## Results

Medians in milliseconds:

| Workload | Returned Rows | Parent Index Visible | Parent Index Invisible |
|---|---:|---:|---:|
| Q2: direct derivative ranking | 20 | 1,623.972 | 1,643.729 |
| Q3: small BERT family | 144 | 0.652 | 93.039 |
| Q3: FLUX.1-dev family | 43,663 | 137.655 | 408.658 |

The BERT root is `google/bert_uncased_L-2_H-128_A-2`. Its family includes 137 direct children
and six further models. FLUX.1-dev has 43,410 direct children and 252 further models.
Totals include each root and count each reached model once at its shortest depth.

The parent index makes these traversals about 143 and 2.97 times faster. Both effects
persist in reverse-order confirmation. Q2's primary medians differ by only 1.2%, less than
the visible design's standard deviation. The confirmation has a larger gap, so there is
no stable Q2 speedup ratio across these cache states.

## What the Plans Show

**Q2:** MySQL scans the parent index in parent order when visible, or the lineage primary
key in child order when hidden. Both plans use nested-loop primary-key lookups for the
parent and child models, process every edge, aggregate 81,612 parent groups, and sort the
leading 20. This query does not switch to a hash join. Scan order changes locality;
substantial buffer-pool misses limit conclusions about small timing differences.

**Q3:** With the index visible, MySQL looks up outgoing edges for the root and each direct
child. Hiding it produces a hash join that scans all 887,410 edges twice for either family.
The counter `Handler_read_next = 1,774,820` represents full index scans here, rather than
selective lookups. Avoiding those unrelated reads matters most for the small family.

All counted Q3 executions had zero buffer-pool misses. The improvement therefore includes
avoiding work on cached rows. Large-family plans still materialize, deduplicate, sort,
and return 43,663 models. Recursive estimates of about 16 rows badly understate both
families; that is an estimate error, not an incorrect answer count.

Both large-family designs record three sort merge passes despite zero disk temporary
tables. Those counters measure different work and do not establish that the hash join spilled.

## Checks and Limits

Ten checks matched independent Python grouping and breadth-first traversal over saved CSVs.
They covered the complete 81,612-parent ranking under both designs, both complete families,
and missing roots. Saved timings reproduce the reported statistics, and cleanup restored
index definitions and visibility, histogram absence, and exact model and edge counts.

Client timings include fetching; ANALYZE is a separate instrumented execution. The results
cover two families at depth two in one Docker environment, not every family or cold caches.

## Reproduce and Inspect

```bash
make experiment SPEC=experiments/specs/e3_derivative_joins.toml
make experiment SPEC=experiments/specs/e3_family_traversal.toml
```

- Q2: [summary](results/e3_derivative_joins/20261120-174614/summary.md),
  [validation](results/e3_derivative_joins/20261120-174614/validation.json),
  [confirmation](results/e3_derivative_joins/20261120-174614/confirmation.json).
- Q3: [summary](results/e3_family_traversal/20261120-174708/summary.md),
  [validation](results/e3_family_traversal/20261120-174708/validation.json),
  [confirmation](results/e3_family_traversal/20261120-174708/confirmation.json).

Each directory retains SQL, plans, counters, server settings, and individual timings.
