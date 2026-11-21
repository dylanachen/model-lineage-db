# E5: leaderboard sorting and deep pages

E5 runs Q11 on the first page and after skipping 100,000 ranked models. Both return 20
rows, ordered by likes, all-time downloads, and model ID, all descending. The final ID
breaks ties consistently across sort and index plans.

## Setup and results

- MySQL 8.4.11, InnoDB, 3,102,720 models, 512 MiB buffer pool.
- Three sort buffers: 32 KiB, 256 KiB, and 16 MiB.
- One index variant: `(likes, downloads_all_time)`, with the 256 KiB buffer. InnoDB's
  secondary index also carries the model primary key.
- Seven measured executions after one warm-up for each of eight cells. A confirmation
  reverses both variant and condition order. Every query has a 60-second session limit.
- Timings include client execution and fetching. No tests or app queries ran concurrently.

Medians in milliseconds:

| Design | First page | Deep page | First page, confirmation | Deep page, confirmation |
|---|---:|---:|---:|---:|
| 256 KiB | 389.911 | 636.744 | 364.653 | 646.324 |
| 32 KiB | 388.820 | 706.993 | 371.439 | 707.848 |
| 16 MiB | 390.259 | 595.981 | 392.112 | 606.485 |
| Ordering index, 256 KiB | 0.343 | 679.654 | 0.229 | 660.284 |

The index makes the first page over 1,000 times faster in the primary pass. Its absolute
sub-millisecond timing includes client overhead, so the exact ratio is environment-specific.
The deep page retains a scan and sort even with the index available. Increasing its sort
buffer from 256 KiB to 16 MiB reduces the primary median by about 6.4%; the confirmation
shows a similar reduction. The 32 KiB buffer is slower for that page in both passes.

## First page: a small heap or early index termination

Without the ordering index, every buffer size scans all models. Optimizer traces explicitly
mark the priority queue as chosen, retaining the top 20 candidates with zero disk-spilled
sort chunks. The trace reports 21 slots and about 14.2 KiB of peak sort memory, which fits
even the smallest tested buffer. More sort memory does little to reduce the full-table read.

With the index, MySQL reads backward in ranking order and stops after 20 entries. The plan
has no sort; counters record one last-entry read and 19 backward reads. This avoids the
3,102,721 table-scan reads seen in the nonindexed cases. The secondary index omits `hub_id`,
so the selected entries still require model-row access.

## Deep page: external sorting at every tested buffer size

Skipping 100,000 rows raises the bounded result to 100,020 candidates. All deep-page plans
read the full model table, and their traces find 3,102,720 input rows. The largest buffer
still records external runs: its trace reports a 686-byte maximum sort-row size and
capacity for 24,456 rows, below that candidate limit.

| Buffer | Initial disk-spilled chunks | Sort merge passes |
|---|---:|---:|
| 32 KiB | 7,914 | 1,320 |
| 256 KiB | 1,117 | 187 |
| 16 MiB | 17 | 3 |

Chunk counts come from separate optimizer-trace executions; merge-pass counts come from
the primary counted executions with the same settings. The larger buffer greatly reduces
merge work, but full-table reading and sorting still dominate much of the runtime.

`Sort_rows` is 100,020 for these executions, although every model was examined. It describes
sort output rather than the number of table rows read. `Created_tmp_disk_tables` is zero
throughout E5; that does not imply the sort stayed in memory. The sort trace and merge
counters identify temporary sort-file activity separately from internal temporary tables.
See the MySQL documentation for
[ORDER BY processing](https://dev.mysql.com/doc/refman/8.4/en/order-by-optimization.html) and
[status counters](https://dev.mysql.com/doc/refman/8.4/en/server-status-variables.html).

## Why the available index is not used for the deep page

The deep-page index variant still has a full-table scan and explicit sort. Its trace leaves
the ordered-access plan unchanged, while the first-page trace selects `ix_e5_likes_dl`.
Thus the index was created successfully and can supply the requested ordering.

An indexed deep-page plan would need to traverse 100,020 entries, and `hub_id` is not covered.
Those row accesses are a plausible cost reason for the optimizer's choice. We did not time
a forced-index alternative, so these results do not establish that it would be slower.
The two 256 KiB deep-page variants use the same scan/sort strategy; their small timing
difference should not be treated as a benefit or penalty caused by the unused index.

## Correctness, costs, and limits

Python heap selection over the saved model CSV computed an independent reference for the
first 100,020 ranked models. All eight returned pages matched their reference slices exactly,
including ties. Four additional checks verified `k=0`. Fixture tests cover all four designs,
adjacent pages, tied sort keys, empty pages, and restoration of the original session buffer.

Every summary statistic was recomputed from saved raw timings. Separate trace executions
checked actual session settings, matching answers, complete trace output, and sufficient
privileges. Tracing was disabled during the timed repetitions. Confirmation files retain
their individual timings as well.

The primary index build took 3.50 seconds. A separate storage pass estimated 73.6 MiB of
added secondary-index allocation, about 14.3% of the model table's prior secondary-index
space. Storage statistics were refreshed with `ANALYZE TABLE` after timing, then the index
was removed and baseline statistics refreshed. These are allocation estimates; write
throughput and index-maintenance overhead were not measured.

Original index definitions and visibility, histogram absence, model count, and sums of
likes and download metrics were unchanged after cleanup. Tests and lint pass. The runner's
warm-up bookkeeping was simplified using the retained timings, with existing zero/nonzero
warm-up regression tests preserving its behavior. No new dependency or framework was added.

The database exceeds the buffer pool, so repeated runs still incur buffer-pool misses.
The two passes support the large first-page index benefit and the deep-page sort behavior,
while remaining local warm-run measurements with cache and run-order limitations.

## Reproduction and evidence

```bash
make experiment SPEC=experiments/specs/e5_external_sort.toml
```

The runner saves timings, counters, and TREE/JSON/ANALYZE plans. Separate diagnostics enable
session optimizer tracing, execute Q11 with the same parameters, read
`information_schema.OPTIMIZER_TRACE`, and disable tracing before further timings.

- [Spec](specs/e5_external_sort.toml)
- [Summary](results/e5_external_sort/20261120-180240/summary.md)
- [Validation and storage](results/e5_external_sort/20261120-180240/validation.json)
- [Reverse-order confirmation](results/e5_external_sort/20261120-180240/confirmation.json)
- [Plans, raw timings, and traces](results/e5_external_sort/20261120-180240/plans)
