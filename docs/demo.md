# Running the Demo

## Recorded Results Without MySQL

For a new checkout, run `make setup` and `make app`. Open **Index Comparisons** in the
sidebar to view saved charts, SQL, plans, and measurement details. Overview and How It
Works also open without a database connection.

## Live Demo

Follow the [README](../README.md) to build the database first. With Docker or OrbStack
running, use these commands from the project root:

```bash
make demo-check
make demo
```

The check requires all 13 tables, populated models and lineage, and the September 23,
2026 snapshot. The launcher prepares two temporary indexes and opens the app at
`http://127.0.0.1:8501`. Existing data stays in the MySQL volume.

Stop with **Ctrl+C in the launching terminal**. The launcher stops Streamlit, removes
its indexes, and restores prior index visibility.

## Using the App

Start with Overview or How It Works, then choose a query from the sidebar. Adjust the
inputs, select **Run Query**, and use **Show Plan** to inspect its access paths.
[Query findings](query-findings.md) explains the counts and their limits.

**Index Comparisons** covers eight specs, 15 scenarios, and 41 design/scenario cells:

| Family | Comparisons |
|---|---|
| E1 | Common, rare, and missing tasks; index visibility and histograms |
| E2 | Index column order for common and rare task rankings |
| E3 | Direct derivative counts and small/large model families |
| E4 | Three growth windows and two historical rankings |
| E5 | First and deep pages under three sort buffers and an ordering index |

Choose an experiment and, where offered, a scenario. The chart, SQL, design changes,
and plans appear together. **Run Details** holds inputs, timings, counters, setup costs,
and retained answer samples. Recorded answers are marked verified only when the bundle
preserves complete matching rows.

### Live Comparisons

**Run Live Comparison** repeats every design for the selected scenario using one warm-up
and seven measured executions. It checks complete ordered answers after fetching, outside
query timing. Plans and index/histogram setup also run outside timing. The display shows
at most 100 answer rows, while verification checks the full answer.

The app hides demo indexes during comparison, applies the spec, and restores indexes,
visibility, histogram distributions, and session settings afterward. Restoring a histogram
refreshes its MySQL timestamp. An advisory lock prevents simultaneous app comparisons;
stop other queries and command-line experiments during measurements.

Live results remain available when changing pages. **Show Recorded Run** returns to the
saved evidence. Failed reruns keep the last successful result. Index builds can take
several minutes; timings still depend on caches and other database activity.

### Examples to Try

- Q1: `text-generation`, created since January 2025, top 20 models.
- Q3: `google/bert_uncased_L-2_H-128_A-2`, two generations; 144 models including the root.
- Q9: distinct direct-parent coverage, so several variants of one parent count once.

## Recovery and Another Port

After an interrupted launch, stop any remaining app and run:

```bash
make demo-restore
make demo-check
make demo
```

Recovery drops reserved demo indexes only when their definitions match the spec. It
restores baseline `fk_` and `uk_` visibility and can be repeated. It leaves other indexes
alone and refuses mismatched definitions. Stop an active demo before recovery.

For a terminal-only launch on another port:

```bash
make demo DEMO_ARGS="--headless --port 8502"
```

`make app` launches ordinary app use without managing demo indexes.
