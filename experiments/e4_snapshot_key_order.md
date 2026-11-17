# E4: snapshot key order

Q7 asks which models gained the most rolling 30-day downloads between two dates. Q8 asks
which models led the download ranking on one historical date. Both need to find snapshots
by date, while the baseline primary key starts with model ID.

## Setup

- MySQL 8.4.11, InnoDB, 512 MiB buffer pool, 256 KiB sort buffer.
- 4,301,993 snapshot rows across 113 dates.
- Baseline: clustered primary key `(model_id, snapshot_date)` only.
- Alternative: keep that primary key and add `(snapshot_date, model_id)`.
- Seven measured runs after one warm-up, returning 20 rows per query.
- Each variant's returned rows and order matched the baseline exactly. The temporary indexes
  were removed and baseline definitions and visibility were checked after each run.

The [growth spec](specs/e4_snapshot_growth.toml) and
[leaderboard spec](specs/e4_snapshot_leaderboard.toml) run separately because each spec measures
one query. Their result directories contain SQL, parameters, settings, counters, and three
plan formats:

- [Q7 results](results/e4_snapshot_growth/20261116-203729/summary.md),
  [validation and storage](results/e4_snapshot_growth/20261116-203729/validation.json).
- [Q8 results](results/e4_snapshot_leaderboard/20261116-203747/summary.md),
  [validation and storage](results/e4_snapshot_leaderboard/20261116-203747/validation.json).

## Timings

Medians in milliseconds:

| Query and condition | Primary key only | Added date-first index | Speedup |
|---|---:|---:|---:|
| Q7: July 31, 2024, one-week growth | 272.094 | 40.664 | 6.69x |
| Q7: September 23, 2026, four-week growth | 335.547 | 87.677 | 3.83x |
| Q7: September 23, 2026, 52-week growth | 334.123 | 67.562 | 4.95x |
| Q8: July 24, 2024 | 254.982 | 21.077 | 12.10x |
| Q8: September 23, 2026 | 256.778 | 41.554 | 6.18x |

## What changed in the plans

The baseline plans scan all 4.3 million snapshot rows to find a date. Model ID is not supplied
for that first step, so the primary key does not provide a date lookup. The measured
`Handler_read_rnd_next` count is 4,301,994 in every baseline cell.

The added index lets MySQL start with one date's rows. July 24 has 24,823 snapshots, about
0.58% of the table; September 23 has 50,014, about 1.16%. The new plans use index lookups
and record no `Handler_read_rnd_next` reads. The primary key remains useful for finding the
other date for an already identified model.

For Q7's four-week comparison, MySQL reads the 50,014 recent snapshots through the new index,
looks up each model's earlier snapshot through the primary key, and keeps 33,849 positive
changes. It then looks up model metadata and selects the top 20. In the baseline plan, model
metadata is joined before checking the earlier snapshot, so it performs model lookups for
all 50,014 recent rows. See the
[baseline plan](results/e4_snapshot_growth/20261116-203729/plans/primary-model-id-snapshot-date__recent-history-4-weeks.analyze.txt)
and [indexed plan](results/e4_snapshot_growth/20261116-203729/plans/index-snapshot-date-model-id__recent-history-4-weeks.analyze.txt).

Q7's join order also changes with the interval. The indexed 52-week plan starts from the
earlier date's 39,674 snapshots, then looks up the recent snapshot by primary key. This uses
a smaller starting set than the recent date's 50,014 rows. The early-history plan similarly
starts from July 24's 24,823 rows. The optimizer can choose either endpoint because the
date-first index supports both aliases of the snapshot table.

The index does not supply the ranking order. Q7 sorts computed download changes and records
`Sort_rows = 20` with no merge passes; its plans show a bounded top-20 sort. Q8 sorts all
24,823 or 50,014 date-matching rows and records one merge pass under both designs. Its
model lookups happen after the sort, for the 20 winners. See the
[recent Q8 plan](results/e4_snapshot_leaderboard/20261116-203747/plans/index-snapshot-date-model-id__recent-snapshot.analyze.txt).

Q8 recorded zero buffer-pool misses in the counted runs for both designs. Its improvement
therefore comes from avoiding unrelated cached rows, rather than fewer physical reads in
those runs. Q7's recent four-week case also reduced recorded buffer-pool misses from
11,516 to 3,294.

## Cost and interpretation

The index took 3.31 seconds to build in the Q7 run and 2.42 seconds in the Q8 run. A separate
storage check estimated 59.6 MiB for the secondary index, compared with 239.8 MiB for the
snapshot table's clustered storage: about 24.8% additional space. Storage was measured after
the timed runs by recreating each index, refreshing table statistics with `ANALYZE TABLE`,
and reading `information_schema.tables`. The index was then removed and baseline statistics
refreshed. These are allocation estimates, not exact row payload sizes.

Keeping model-first clustering and adding a date-first access path supports both per-model
history and cross-model date queries. The added index contains no downloads or likes, so
the base table is still needed for those metrics. Writes would also have to maintain the
secondary index; this experiment measures its build time and storage, not update throughput.

These timings describe repeated warm runs on one local Docker environment. First-run timings
are not cold-cache measurements. Counters describe one measured execution per cell, while
timings are medians of seven. The four-week Q7 baseline had a 34.8 ms standard deviation;
the indexed case had 4.4 ms. Raw timing summaries and the environment are retained with each run.
