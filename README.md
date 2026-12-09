# model-lineage-db

A MySQL database and explorer for [Hugging Face models](https://huggingface.co/models)
and their lineage. It records which models are fine-tuned, adapted, quantized, or merged
from others, along with their datasets, papers, tags, and download history.

The main focus is database design and query performance. The experiments compare indexes,
execution plans, sorting, and joins on the same dataset. Schema decisions and data-cleaning
rules are documented in [docs/design.md](docs/design.md).

## Review the Project

The saved reports and experiment results can be read without downloading the data or
starting MySQL.

| Material | What It Covers |
|---|---|
| [Design notes](docs/design.md) and [ER diagram](docs/figures/model-lineage-er.png) | Sources, relationships, keys, cleaning rules, and schema decisions |
| [Query workload](sql/queries/README.md) and [findings](docs/query-findings.md) | Eleven queries, their results, and interpretation limits |
| [Validation reports](docs/evidence/README.md) | Transform/load reports, row counts, foreign-key checks, and saved query verification |
| [Experiment guide](experiments/README.md) | E1–E5 specs, measured results, execution plans, and measurement protocol |
| [Demo guide](docs/demo.md) | App navigation, recorded comparisons, live runs, and recovery |

The database contains **3,102,720 models and 24,000,653 rows across 13 tables**.
Results describe the saved input, rather than the current contents of the Hub.

## Setup

Requirements: Python 3.11+, git, and make. Docker is needed for MySQL; start Docker or
OrbStack before starting the database.
The Compose file pins MySQL to **8.4.11**, the version used for the reported measurements.

```bash
git clone https://github.com/dylanachen/model-lineage-db.git
cd model-lineage-db
make setup # create .venv, install dependencies, enable hooks, copy the config template
# Set MYSQL_PASSWORD and MYSQL_ROOT_PASSWORD in .env to your own local passwords.
make db-up # start MySQL 8.4 and wait for it to be healthy
```

Configuration is loaded from environment variables and the local `.env` file. Use
`.env.example` as the template. Keep credentials and generated data out of git.

To inspect recorded comparisons without Docker or a loaded database, run `make setup`
and `make app`, then open **Index Comparisons** in the sidebar. Overview and How It Works
also open without MySQL. Running queries and live comparisons requires the loaded database.

## Build the Database

The bulk snapshot used for this project is
`e7b6edf225e320ec9b5bbea0eb9866dbc71860d7`. Set `HUB_STATS_REVISION` to that SHA in your local
configuration to reproduce it; `.env.example` already uses this value. Add a Hugging Face
token to `HF_TOKEN` for authenticated acquisition and higher API rate limits.

```bash
make download # download the pinned models, datasets, and papers
make profile # inspect the raw data
make enrich # resolve renamed datasets and missing papers through the Hub API
make weekly # fetch weekly download and like counts for tracked models
make transform # write one CSV per table
make schema # create the MySQL tables
make load # load the CSVs and check foreign keys
```

The transform and load commands write reports under `data/processed/`. Raw files and profiling
results also stay under `data/`. Bulk data, CSVs, and the MySQL volume are not included in
the repository. The build downloads large source files and needs several GB of local storage.

The reported history covers **113 dates from July 24, 2024 through September 23, 2026**.
`make weekly` fetches the dates currently available from the source, and API enrichment
can change. A fresh build can therefore differ from the saved database. The
[evidence guide](docs/evidence/README.md) records input fingerprints and explains what is
needed to reproduce the same historical results.

Run `make schema` only when creating the tables. Starting an existing database with
`make db-up` keeps its data volume. The schema command also has a destructive
`--reset --yes` option for an intentional rebuild.

## Run Experiments

```bash
make experiment SPEC=experiments/specs/e2_filter_order.toml
```

Each spec defines the query, parameters, indexes, and session settings to compare. The runner
restores its index changes after each variant. The baseline schema contains only primary,
unique, and foreign-key indexes; additional indexes belong in experiment specs.

Results go under `experiments/results/`. See [experiments/README.md](experiments/README.md)
for the spec format, measurement notes, and saved outputs.

## Run the App

```bash
make app
```

Choose a query from the sidebar, adjust its inputs, and run it. Each page shows the
results, SQL, and execution plan. **How It Works** explains the pipeline and measurements.

**Index Comparisons** opens saved results for all 15 scenarios. Live comparisons repeat
the selected scenario, check complete ordered answers, and restore temporary index and
statistics changes. Historical queries default to September 23, 2026; missing observations
are excluded rather than treated as zero.

## Demo

```bash
make demo-check # check the loaded database and historical date
make demo # prepare comparison indexes and launch the app
```

Ctrl+C stops the app and restores its index changes. `make demo-restore` removes leftovers
after an interrupted launch. See [docs/demo.md](docs/demo.md) for comparison coverage,
recovery behavior, and alternate-port commands.

## Daily Collection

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
make test # run tests
make lint # check lint and formatting
make format # format Python and apply lint fixes
```

With MySQL running, use `MODELLINEAGE_TEST_MYSQL=1 make test` to include the database tests.
They use separate fixture tables and remove them after each test.
Without that flag, MySQL tests are skipped. Fixture tests and the archived full-data
verification records cover different checks; see the [evidence guide](docs/evidence/README.md).
