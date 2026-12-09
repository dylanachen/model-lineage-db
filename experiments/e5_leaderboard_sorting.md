# E5: Leaderboard Sorting and Deep Pages

Q11 returns 20 models ordered by likes, all-time downloads, and model ID, all descending.
E5 compares the first page with a page after skipping 100,000 rows.

Runs used MySQL 8.4.11, 3,102,720 models, and a 512 MiB buffer pool. Three sort buffers
were compared with an ordering index on `(likes, downloads_all_time)` using the 256 KiB
buffer. InnoDB also carries the model primary key in that index. Each cell had one
warm-up and seven measured executions, with a 60-second query limit.

## Results

Medians in milliseconds:

| Design | First Page | Deep Page |
|---|---:|---:|
| 256 KiB | 389.911 | 636.744 |
| 32 KiB | 388.820 | 706.993 |
| 16 MiB | 390.259 | 595.981 |
| Ordering index, 256 KiB | 0.343 | 679.654 |

The index improves the first page by over 1,000 times in this run. The deep page still
uses a scan and sort. Increasing the buffer from 256 KiB to 16 MiB reduces its median
by about 6.4%. Reverse-order confirmation preserves these effects. Exact ratios depend
on the environment, especially for timings below one millisecond.

## What the Plans Show

**First page:** without the index, MySQL scans all models and uses a small priority queue
to retain the best 20. Traces show no spilled chunks and about 14.2 KiB of peak sort memory.
Even the smallest buffer fits that heap, so larger buffers do little. With the index,
MySQL reads backward and stops after 20 entries, avoiding both the scan and sort.

**Deep page:** skipping 100,000 rows requires 100,020 candidates. Every tested design
scans the full table. Even the 16 MiB buffer spills because its traced capacity is
24,456 rows, below the candidate limit.

| Buffer | Initial Spilled Chunks | Sort Merge Passes |
|---|---:|---:|
| 32 KiB | 7,914 | 1,320 |
| 256 KiB | 1,117 | 187 |
| 16 MiB | 17 | 3 |

Chunks come from separate optimizer-trace executions; merge passes come from the counted
runs. `Sort_rows = 100,020` describes sort output, not all rows examined. Zero
`Created_tmp_disk_tables` does not mean the sort stayed in memory: internal temporary
tables and sort files are different. See MySQL's [ORDER BY documentation](https://dev.mysql.com/doc/refman/8.4/en/order-by-optimization.html)
and [status counters](https://dev.mysql.com/doc/refman/8.4/en/server-status-variables.html).

MySQL can use the ordering index, as the first page demonstrates, but does not choose it
for the deep page. Traversing 100,020 entries would also require row fetches for `hub_id`,
which the index does not cover. That is a plausible cost explanation, not a measured
forced-index comparison. Small differences between the two 256 KiB scan/sort timings
should not be attributed to the unused index.

## Checks and Costs

Independent Python heap selection over saved CSVs matched all eight returned pages,
including ties. Four further checks covered `k=0`. Statistics were recomputed from saved
raw timings. Optimizer tracing ran separately from the measured repetitions.

The index took 3.50 seconds to build. A separate statistics refresh estimated 73.6 MiB of
added allocation. Write maintenance was not measured. Cleanup restored baseline indexes
and visibility, histogram absence, model count, and sums of likes and download metrics.
These are local warm runs with cache and run-order limits.

## Reproduce and Inspect

```bash
make experiment SPEC=experiments/specs/e5_external_sort.toml
```

[Summary](results/e5_external_sort/20261120-180240/summary.md),
[validation and storage](results/e5_external_sort/20261120-180240/validation.json),
[reverse-order confirmation](results/e5_external_sort/20261120-180240/confirmation.json),
and [plans, raw timings, and traces](results/e5_external_sort/20261120-180240/plans/)
retain the measurements behind these results.
