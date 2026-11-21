# Common tasks. Run `make help` for the list. Variables can be overridden, e.g. `make experiment SPEC=...`.
PY      ?= .venv/bin/python
BIN     ?= .venv/bin
SPEC    ?= experiments/specs/e2_filter_order.toml
DEMO_ARGS ?=

.DEFAULT_GOAL := help
.PHONY: help setup hooks db-up db-down db-logs db-shell nosql-up \
        download profile collect weekly enrich transform schema load experiment app demo demo-check \
        demo-restore test lint format

help:  ## Show this help
	@grep -E '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  %-12s %s\n", $$1, $$2}'

setup: ## Create .venv, install the package with dev + app extras, enable git hooks, create .env
	python3 -m venv .venv
	$(PY) -m pip install --upgrade pip
	$(PY) -m pip install -e ".[dev,app]"
	@$(MAKE) --no-print-directory hooks
	@test -f .env || (cp .env.example .env && echo "Created .env from .env.example - fill in your values.")

hooks: ## Point git at the versioned hooks in .githooks/
	git config core.hooksPath .githooks
	@echo "git hooks enabled (.githooks/)"

# ---- Phase 3: database service ------------------------------------------------
db-up: ## Start MySQL (docker compose) and wait until healthy
	docker compose up -d --wait mysql

db-down: ## Stop database containers (data volume is kept)
	docker compose down

db-logs: ## Tail MySQL logs
	docker compose logs -f mysql

db-shell: ## Open a mysql shell as the project user (prompts for the password)
	docker compose exec mysql sh -c 'mysql -u"$$MYSQL_USER" -p "$$MYSQL_DATABASE"'

nosql-up: ## Start MongoDB for the optional NoSQL phase
	docker compose --profile nosql up -d mongo

# ---- Phase 0-2: data ---------------------------------------------------------
download: ## Phase 1: download the pinned hub-stats snapshot
	$(BIN)/lineage-download

profile: ## Phase 0: profile the downloaded snapshot -> data/profiling/profile_report.md
	$(BIN)/lineage-profile

collect: ## Phase 1: collect today's top-N models from the Hub API
	$(BIN)/lineage-collect

weekly: ## Phase 1: fetch weekly popularity history for tracked models (resumable)
	$(BIN)/lineage-weekly

enrich: ## Phase 1: resolve renamed datasets and missing papers via the Hub API
	$(BIN)/lineage-enrich

transform: ## Phase 2: build per-table CSVs in data/processed/
	$(BIN)/lineage-transform

# ---- Phase 3: schema + load ---------------------------------------------------
schema: ## Create tables from sql/schema/
	$(BIN)/lineage-schema

load: ## Bulk-load data/processed/*.csv into MySQL and print a load report
	$(BIN)/lineage-load

# ---- Phase 5: experiments -----------------------------------------------------
experiment: ## Run one experiment spec (SPEC=path/to/spec.toml)
	$(BIN)/lineage-experiment $(SPEC)

# ---- Phase 7: UI ---------------------------------------------------------------
app: ## Launch the Streamlit app
	$(BIN)/streamlit run src/modellineage/app/streamlit_app.py

demo-check: db-up ## Check the loaded data needed by the demo
	$(PY) -m modellineage.app.demo check

demo: db-up ## Prepare temporary demo indexes, run the app, and restore indexes on exit
	$(PY) -m modellineage.app.demo run $(DEMO_ARGS)

demo-restore: db-up ## Remove leftover demo indexes and restore baseline index visibility
	$(PY) -m modellineage.app.demo restore

# ---- Quality -------------------------------------------------------------------
test: ## Run unit tests
	$(BIN)/pytest

lint: ## Lint and check formatting
	$(BIN)/ruff check .
	$(BIN)/ruff format --check .

format: ## Auto-format and fix lint issues
	$(BIN)/ruff format .
	$(BIN)/ruff check --fix .
