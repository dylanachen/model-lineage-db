# Running the demo

The demo uses the loaded MySQL database and two temporary indexes. Start Docker or OrbStack,
then run these commands from the repository root:

```bash
make demo-check
make demo
```

The app opens at `http://127.0.0.1:8501`. The commands start MySQL with its existing volume.
For a new checkout, first follow the setup and database-building commands in the README.
The readiness check requires all thirteen tables, populated models and lineage, and results
for the September 23, 2026 snapshot.

Stop the demo with **Ctrl+C in its terminal**. The launcher stops Streamlit, removes its
indexes, and restores the index visibility that existed before launch. Data stays intact.

## Live comparisons

The index definitions are in
[`experiments/specs/demo_indexes.toml`](../experiments/specs/demo_indexes.toml). The spec uses
the same format as the experiments; Q8 is its readiness query. Its two indexes are:

| Table | Demo index | Columns |
|---|---|---|
| model_snapshot | ix_demo_snapshot_date_model | snapshot_date, model_id |
| model | ix_demo_likes_dl | likes, downloads_all_time |

Neither replaces a baseline FK index. Use the indexes named `ix_demo_...` for the comparisons
below. The app retains query inputs while switching between query and index pages.

### Historical leaderboard and date access

1. Select **q08_top_models_in_week**. Use September 23, 2026 and `k = 20`.
2. Run the query, then show its TREE plan. The plan uses `ix_demo_snapshot_date_model` to
   find one date before sorting its download ranking.
3. On **Physical design**, choose **model_snapshot** and switch that index off.
4. Return to Q8, run it, and show the plan again. The rows and their order stay the same;
   the plan now scans snapshots to find the date.
5. Switch the index back on. ANALYZE can show actual rows and timings for either design.

This illustrates composite-key order: the baseline primary key begins with model ID,
while this query starts from a date. The result covers the tracked cohort rather than the
entire historical Hub. See [E4](../experiments/e4_snapshot_key_order.md) for repeated timings.

### Likes leaderboard and sorting

1. Select **q11_leaderboard_page**, set `offset = 0` and `k = 20`, then run it and show its
   plan. The visible `ix_demo_likes_dl` index supplies descending order through a backward scan.
2. On **Physical design**, choose **model** and switch `ix_demo_likes_dl` off.
3. Return to Q11 and repeat. The first-page inputs are retained and the answers stay the
   same; the plan scans and sorts the models.
4. Switch the index back on, set `offset = 100000`, and repeat. In the measured workload,
   MySQL chooses a scan and sort for this deep page even with the index available.

Likes and all-time downloads come from the pinned bulk snapshot. Model ID resolves ties.
Live captions time a single execution; [E5](../experiments/e5_leaderboard_sorting.md) contains
the repeated measurements, sort traces, and their limitations.

## Other queries to show

- Q1: `text-generation`, created since January 2025, top 20 by 30-day downloads.
- Q3: `google/bert_uncased_L-2_H-128_A-2`, `max_depth = 2`; 144 models including the root.
  Explain the cycle guard and shortest generation when several paths reach a model.
- Q9: quantizer coverage counts distinct direct parents, so several variants of one model
  do not inflate coverage.

The [query findings](query-findings.md) explain missing tasks, declared metadata links,
historical cohort selection, and differences between bulk and historical metrics.

## Recovery and another port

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
