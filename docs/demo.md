# Running the Demo

## Recorded Results Without MySQL

For a new checkout, run `make setup` and `make app`. Open **Index Comparisons** from the
sidebar to inspect saved charts, SQL, plans, and measurement details. Overview and
How It Works also work without a database connection. Query execution and live comparisons
need the loaded MySQL database.

## Live Demo

The demo uses the loaded MySQL database and two temporary indexes. Start Docker or OrbStack,
then run these commands from the repository root:

```bash
make demo-check
make demo
```

The app opens at `http://127.0.0.1:8501` on an overview with starting points and a short
guide. Use the grouped sidebar links to move between pages. The commands start MySQL with
its existing volume. For a new checkout, first follow the setup and database-building
commands in the README.

The readiness check requires all thirteen tables, populated models and lineage, and results
for the September 23, 2026 snapshot.

Stop the demo with **Ctrl+C in its terminal**. The launcher stops Streamlit, removes its
indexes, and restores the index visibility that existed before launch. Data stays intact.

## Finding Your Way Around

The overview has fully clickable starting cards and a query map branching from the shared
database into the four question groups. Each query name in the map links to its page.

Section headings use the same text colors in the sidebar, on pages, and in overview links:

- Blue: **Explore Models** for search and rankings.
- Purple: **Model Connections** for families, datasets, papers, and quantizers.
- Green: **Download History** for saved rankings and growth.
- Orange: **Query Performance** for leaderboard pagination and index comparisons.

**How It Works** sits directly below **Overview** in the sidebar. It follows the data from its sources into MySQL, then explains how inputs
reach the saved SQL and how results and plans are produced. It links to the original data sources and uses the actual Q8 SQL as
an example and separates live query timings from repeated experiment measurements.

## Experiment Comparisons

Open **Query Performance → Index Comparisons**. Choose an experiment and scenario.
Saved results appear immediately, without running queries or requiring MySQL. Each view
shows the timing chart, a short explanation, SQL, design changes, and estimated or measured
plans for every design. A scenario selector appears only when there is more than one choice.
**Run Details** is closed by default and holds the inputs, repetition settings, timing table,
work counters, result preview, server settings, setup costs, and individual timings where
the recorded run preserved them. Chart labels wrap to show the full design name.

| Family | Experiments | Scenarios | Designs per Scenario |
|---|---|---|---|
| E1 | Task filters; models without a task | Common, rare, unassigned | 3 |
| E2 | Filtering and ranking | Common, rare | 4 |
| E3 | Derivative counts; family traversal | Global, small family, large family | 2 |
| E4 | Download changes; historical rankings | Three date windows; two snapshot dates | 2 |
| E5 | Sorting and pagination | First page, deep page | 4 |

The page covers eight specs, 15 scenarios, and 41 variant/condition cells. The recorded run
identifier appears above each chart. Recorded answers are shown when the validation bundle
preserves complete rows; matching row counts alone are not labeled as verified answers.

### Live Runs

Choose **Run Live Comparison** to repeat all designs for the selected scenario. The app
uses the original experiment runner: one warm-up and seven measured executions per design,
in specification order. Every warm-up and measured execution must return identical columns,
values, and row order. Plans execute separately. The first 100 result rows are displayed;
verification includes the entire answer, including the large model family.

Live results persist when inspecting plans or visiting another page. After a successful live
run, **Show Recorded Run** returns to the archived evidence. A failed rerun keeps the last
successful result visible. Other scenarios keep their own results.

The app temporarily hides the two indexes prepared by `make demo` so they cannot contaminate
the experiment baseline. Each spec applies its own indexes, visibility changes, histogram,
or session settings. The existing runner handles implicit FK index replacement and restores
the original database state after success or failure. Histogram distributions are restored,
but MySQL refreshes their update timestamp. Table data stays unchanged.

An advisory lock prevents simultaneous app comparisons. Use one presenter and pause other
queries, collection, and command-line experiments during a live comparison. Index creation
can take several minutes. Query medians exclude index creation, histogram setup, connection
setup, answer checks, and plan collection. They still depend on cached data and other activity.

### What to Look For

- **E1:** rare-task lookups help; scanning can win when most models match. Compare the
  estimated matching population with the actual aggregate count. An invisible FK index
  retains statistics, so a histogram need not change equality estimates.
- **E2:** column order changes filtering, sorting, and how soon a limited query can stop.
  Compare the common and rare tasks rather than choosing a universal winner.
- **E3:** the global count processes all edges with either design. Recursive traversal
  benefits more directly from parent lookups; the large family still returns 43,663 rows.
- **E4:** date-first indexes reduce snapshot scans, but ranking still sorts. The history is
  a tracked cohort. Q7 measures change in a rolling 30-day count, not interval downloads.
- **E5:** the ordering index helps the first page. MySQL may prefer a scan and sort for the
  deep page. Sort merge passes show merge work; zero disk temporary tables does not rule
  out sort spills.

## Other Queries to Show

- Q1: `text-generation`, created since January 2025, top 20 by 30-day downloads.
- Q3: `google/bert_uncased_L-2_H-128_A-2`, `max_depth = 2`; 144 models including the root.
  Explain the cycle guard and shortest generation when several paths reach a model.
- Q9: quantizer coverage counts distinct direct parents, so several variants of one model
  do not inflate coverage.

The [query findings](query-findings.md) explain missing tasks, declared metadata links,
historical cohort selection, and differences between bulk and historical metrics.

## Recovery and Another Port

If the terminal or launcher was killed before cleanup, stop any remaining app and run:

```bash
make demo-restore
make demo-check
make demo
```

Recovery removes only the reserved demo indexes whose definitions match the spec. It resets
baseline `fk_` and `uk_` indexes to visible and can be run repeatedly. It refuses to drop a
reserved index with different columns, direction, prefix lengths, or uniqueness. Other
indexes are not dropped. Stop an active demo before running recovery or experiments.

For a different local port or a terminal-only launch:

```bash
make demo DEMO_ARGS="--headless --port 8502"
```

`make app` remains available for ordinary use. The demo launcher manages its own indexes;
benchmark commands independently create and restore their experiment variants.
