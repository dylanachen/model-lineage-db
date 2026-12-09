# E4: Snapshot Key Order

Q7 compares rolling 30-day downloads between two dates. Q8 ranks models on one date.
Both need date lookups, while the baseline primary key starts with model ID.

The alternative keeps `(model_id, snapshot_date)` and adds `(snapshot_date, model_id)`.
Runs used MySQL 8.4.11, 4,301,993 snapshot rows across 113 dates, a 512 MiB buffer pool,
and a 256 KiB sort buffer. Each cell had one warm-up and seven measured executions.

## Results

Medians in milliseconds; every query returns 20 rows:

| Query and Condition | Primary Key Only | Added Date-First Index | Speedup |
|---|---:|---:|---:|
| Q7: July 31, 2024, one-week growth | 272.094 | 40.664 | 6.69x |
| Q7: September 23, 2026, four-week growth | 335.547 | 87.677 | 3.83x |
| Q7: September 23, 2026, 52-week growth | 334.123 | 67.562 | 4.95x |
| Q8: July 24, 2024 | 254.982 | 21.077 | 12.10x |
| Q8: September 23, 2026 | 256.778 | 41.554 | 6.18x |

## What the Plans Show

Baseline plans scan the whole snapshot table, recording 4,301,994 table-scan reads.
The new index starts from one date: 24,823 observations on July 24 or 50,014 on
September 23. The primary key then supports the other-date lookup for each model.

For Q7's four-week comparison, the indexed plan checks earlier snapshots before joining
model metadata. Only the 33,849 positive changes reach that join. The baseline joins
metadata for all 50,014 recent observations first. In the 52-week plan, MySQL instead
starts with the earlier date's 39,674 observations. Either endpoint can use the new index.

The index narrows the search but does not supply ranking order. Q7 sorts computed changes
with a bounded top-20 sort. Q8 sorts all date-matching rows and records one merge pass
under both designs; model metadata is fetched for the 20 winners after sorting.

Q8 recorded zero buffer-pool misses in both designs. Its improvement comes from avoiding
unrelated cached rows. Q7's recent four-week case reduced misses from 11,516 to 3,294.

## Costs and Checks

Build times were 3.31 seconds for Q7 and 2.42 seconds for Q8. A separate storage pass
estimated 59.6 MiB for the added index, about 24.8% of the table's clustered allocation.
These are allocation estimates collected after timing with refreshed table statistics.
The index omits downloads and likes, so metric reads still need the base table. Write
maintenance costs were not measured.

Complete ordered answers matched across designs. Temporary indexes were removed and
baseline definitions and visibility restored. Timings are local warm-run medians;
counters describe one execution per cell, and first-run times are not cold-cache results.

## Reproduce and Inspect

```bash
make experiment SPEC=experiments/specs/e4_snapshot_growth.toml
make experiment SPEC=experiments/specs/e4_snapshot_leaderboard.toml
```

- Q7: [summary and plans](results/e4_snapshot_growth/20261116-203729/summary.md),
  [validation and storage](results/e4_snapshot_growth/20261116-203729/validation.json).
- Q8: [summary and plans](results/e4_snapshot_leaderboard/20261116-203747/summary.md),
  [validation and storage](results/e4_snapshot_leaderboard/20261116-203747/validation.json).
