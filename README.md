# model-lineage-db

A MySQL database of open-model lineage: which models are fine-tuned, adapted, quantized, or merged
from which, together with the datasets and papers behind them and how their popularity changes over
time. Built from a reproducible, commit-pinned snapshot of Hugging Face Hub metadata, with a query
workload and experiments on indexing, sorting, joins, and execution plans.

Developed as the term project for USC DSCI 551 (Foundations of Data Management), Fall 2026.

Design decisions and reasoning: [`docs/design.md`](docs/design.md).

## Project phases

| Phase | What | Where | Command |
|---|---|---|---|
| 0 Profiling | Measure the raw data before designing the schema | `src/modellineage/profiling/` | `lineage-profile` |
| 1 Acquisition | Pinned bulk snapshot; weekly history; API enrichment; daily API snapshots | `src/modellineage/acquisition/`, `.github/workflows/` | `lineage-download`, `lineage-weekly`, `lineage-enrich`, `lineage-collect` |
| 2 Transform | Raw Parquet -> one CSV per table | `src/modellineage/transform/` | `lineage-transform` |
| 3 Database | Schema, bulk load, integrity checks | `sql/schema/`, `src/modellineage/database/`, `compose.yaml` | `lineage-schema`, `lineage-load` |
| 4 Workload | Annotated application queries | `sql/queries/` | used by phases 5 and 7 |
| 5 Experiments | Physical design and query-plan analysis | `experiments/`, `src/modellineage/experiments/` | `lineage-experiment SPEC` |
| 6 NoSQL (optional) | Document-store comparison | `src/modellineage/nosql/` | `make nosql-up` |
| 7 Interface | Streamlit app over the live database | `src/modellineage/app/` | `make app` |
| Docs | Design notes, proposal, report | `docs/` | |

## Repository layout

```
.
├── compose.yaml               MySQL 8.4 (+ optional MongoDB) for local development
├── docker/mysql/conf.d/       pinned server settings used by every experiment
├── sql/
│   ├── schema/                DDL, applied in numeric order (99_drop_all.sql only on reset)
│   └── queries/               workload queries with name / question / param headers
├── src/modellineage/
│   ├── common/                config, MySQL + DuckDB helpers, SQL-file parsing, data sources
│   ├── profiling/             phase 0
│   ├── acquisition/           phase 1
│   ├── transform/             phase 2
│   ├── database/              phase 3
│   ├── experiments/           phase 5 runner and spec format
│   ├── nosql/                 phase 6
│   └── app/                   phase 7
├── experiments/
│   ├── specs/                 one TOML file per experiment
│   └── results/               generated plans, timings, and summaries (committed as evidence)
├── docs/                      design notes, proposal, report
├── tests/                     unit tests for the pure-Python logic
└── data/                      generated data (not committed; see data/README.md)
```

## Setup

Requirements: Python 3.11+, Docker, and git. `make` is optional; each target is a single command
listed in the `Makefile`.

```bash
make setup          # .venv, editable install with dev + app extras, git hooks, .env from template
# edit .env: HF_TOKEN, MySQL passwords, optional HF_SNAPSHOT_REPO
make db-up          # start MySQL 8.4 and wait until it is healthy
```

Without `make`:

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev,app]"
git config core.hooksPath .githooks
cp .env.example .env
docker compose up -d --wait mysql
```

## Reproducing the database

```bash
lineage-download                 # pinned hub-stats snapshot -> data/raw/hub-stats (prints the SHA)
lineage-profile                  # data/profiling/profile_report.md
lineage-enrich                   # renamed-dataset aliases + missing papers (Hub API)
lineage-weekly                   # weekly popularity history for tracked models (resumable)
lineage-transform                # data/processed/<table>.csv
lineage-schema                   # create tables (add --reset --yes to rebuild from scratch)
lineage-load                     # bulk load + integrity checks -> data/processed/load_report.md
```

Set `HUB_STATS_REVISION` in `.env` to the SHA printed by `lineage-download` so every later run uses
the same snapshot.

## Running experiments

```bash
lineage-experiment experiments/specs/e2_filter_order.toml
```

See [`experiments/README.md`](experiments/README.md) for the spec format and outputs.

## Daily API collection

`.github/workflows/collect-daily.yml` runs `lineage-collect --upload` every day and stores the file
in a private Hugging Face dataset repo. Configure the repository secret `HF_TOKEN` (write access to
that repo) and the variable `HF_SNAPSHOT_REPO`. Run it once manually from the Actions tab to test.

## Configuration and secrets

All configuration is read from environment variables, usually via `.env` (template:
`.env.example`). `.env` and `data/` are git-ignored, and the pre-commit hook in `.githooks/`
blocks environment files, key material, token-like strings, generated data, and files over 5 MiB.

## Development

```bash
make test           # unit tests
make lint           # ruff lint + format check
make format         # auto-format
```
