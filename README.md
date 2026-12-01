# model-lineage-db

A MySQL database and explorer for [Hugging Face models](https://huggingface.co/models)
and their lineage. It records which models are fine-tuned, adapted, quantized, or merged
from others, along with their datasets, papers, tags, and download history.

The main focus is database design and query performance. The experiments compare indexes,
execution plans, sorting, and joins on the same dataset. Schema decisions and data-cleaning
rules are documented in [docs/design.md](docs/design.md).

## What's implemented

- A data pipeline for a pinned Hub metadata snapshot, API enrichment, and weekly history.
- Thirteen MySQL tables, a bulk loader, and row-count and foreign-key checks.
- Queries for top models and datasets by task, author and quantizer rankings, model families,
  paper reach, historical downloads, download growth, literal name search, and leaderboard pages.
- An experiment runner that saves plans, timings, counters, and server settings.
- A Streamlit app for running queries, viewing plans, and comparing index access paths.
- A daily collection script and GitHub Actions workflow for API snapshots.

## Setup

Requirements: Python 3.11+, Docker, and git. Start Docker or OrbStack before starting MySQL.

```bash
make setup          # create .venv, install dependencies, enable hooks, copy the config template
# Fill in .env with your MySQL settings and Hugging Face token.
make db-up          # start MySQL 8.4 and wait for it to be healthy
```

Configuration is loaded from environment variables and the local `.env` file. Use
`.env.example` as the template. Keep credentials and generated data out of git.

The Makefile lists the underlying commands if you prefer running them directly.

## Build the database

The bulk snapshot used for this project is
`e7b6edf225e320ec9b5bbea0eb9866dbc71860d7`. Set `HUB_STATS_REVISION` to that SHA in your local
configuration to reproduce it.

```bash
make download       # download the pinned models, datasets, and papers
make profile        # inspect the raw data
make enrich         # resolve renamed datasets and missing papers through the Hub API
make weekly         # fetch weekly download and like counts for tracked models
make transform      # write one CSV per table
make schema         # create the MySQL tables
make load           # load the CSVs and check foreign keys
```

The transform and load commands write reports under `data/processed/`. Raw files and profiling
results also stay under `data/`, which is not included in the repository.

Run `make schema` only when creating the tables. Starting an existing database with
`make db-up` keeps its data volume. The schema command also has a destructive
`--reset --yes` option for an intentional rebuild.

## Run experiments

```bash
make experiment SPEC=experiments/specs/e2_filter_order.toml
```

Each spec defines the query, parameters, indexes, and session settings to compare. The runner
restores its index changes after each variant. The baseline schema contains only primary,
unique, and foreign-key indexes; additional indexes belong in experiment specs.

Results go under `experiments/results/`. See [experiments/README.md](experiments/README.md)
for the spec format, measurement notes, and saved outputs.

## Run the app

```bash
make app
```

The app opens with clickable starting cards and a query map linking to each query page.
Sidebar links group model search and rankings, model connections, download history, and
query performance. Each query
page presents inputs, results, a Query Structure table, SQL, and an execution plan. Long SQL and
plan output scroll within their own blocks.
The **Index Comparisons** page covers all five experiment families: task selectivity, index
column order, joins, snapshot access, and sorting. Saved timings and plans load immediately
for all 15 scenarios. **Run Live Comparison** repeats every design in the selected scenario,
checks complete ordered answers, and restores temporary index and statistics changes.
Detailed timings, counters, and setup records are grouped under **Run Details**.
The queries and their defaults come from the annotated SQL files in `sql/queries/`.
**How It Works**, directly below **Overview** in the sidebar, explains the data pipeline, SQL execution,
plans, timings, and where to find the supporting code and evidence.

The historical queries default to September 23, 2026, the latest date in the loaded weekly
history. Q7 compares rolling 30-day downloads with the count exactly N weeks earlier; Q8 shows
the leaderboard for a selected date. Missing observations are excluded from comparisons.

## Demo

```bash
make demo-check     # check the loaded database and historical date
make demo           # prepare comparison indexes and launch the app
```

Ctrl+C stops the app and restores its index changes. `make demo-restore` removes leftovers
after an interrupted launch. See [docs/demo.md](docs/demo.md) for comparison coverage,
recovery behavior, and alternate-port commands.

## Daily collection

```bash
make collect
```

This writes a local snapshot of the top 20,000 models by downloads. The workflow in
`.github/workflows/collect-daily.yml` is configured to run daily and upload snapshots to a
private Hugging Face dataset. It needs the `HF_TOKEN` repository secret and the
`HF_SNAPSHOT_REPO` repository variable.

The transform reads local files in `data/raw/collector/`. Download remote daily files there
before transforming if you want to include them in the database.

## Layout

| Directory | Contents |
|---|---|
| `src/modellineage/` | Python pipeline, database helpers, experiment runner, and app |
| `sql/schema/` | Baseline table definitions |
| `sql/queries/` | Workload SQL and parameter headers |
| `experiments/` | Experiment specs and saved results |
| `docker/mysql/conf.d/` | MySQL settings shared by the experiments |
| `docs/` | Database design notes and report materials |
| `tests/` | Automated tests |

## Development

```bash
make test           # run tests
make lint           # check lint and formatting
make format         # format Python and apply lint fixes
```

With MySQL running, use `MODELLINEAGE_TEST_MYSQL=1 make test` to include the database tests.
They use separate fixture tables and remove them after each test.
