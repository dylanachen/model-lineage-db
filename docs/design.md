# Design notes

Living record of the project's design decisions and the reasoning behind them. Sections map to
the proposal and final-report structure. Status: **v0, pre-profiling** - items marked *(verify)*
are confirmed or revised from `data/profiling/profile_report.md`.

## 1. Problem and scope

A relational database of the Hugging Face Hub ecosystem - models, datasets, papers, and the
lineage between models (fine-tunes, adapters, quantizations, merges) - supporting questions such as
which base models spawn the most derivatives, which datasets train models for a task, and how
popularity changes over time. The emphasis is database design, physical design, and query
processing, per the course guidelines (solo scope: appropriate indexes with before/after
comparisons, and explanations of representative execution plans).

## 2. Data sources

| Source | Role | Access |
|---|---|---|
| `cfahlgren1/hub-stats` (HF dataset) | Primary bulk snapshot: ~3.09M models, ~1.06M datasets, ~102k arXiv papers (Sept 2026) | Parquet, downloaded pinned to a commit SHA |
| `hfmlsoc/hub_weekly_snapshots` (HF dataset) | Weekly history for `model_snapshot` | Parquet *(verify layout)* |
| Hugging Face Hub API | Daily top-N model snapshots; enrichment of arXiv papers missing from the bulk split | `huggingface_hub`; ~1,000 API calls / 5 min with a free token |

Reproducibility: the loaded snapshot is identified by the commit SHA in
`data/raw/hub-stats/manifest.json`, pinned via `HUB_STATS_REVISION`.

Relationships are derived, not given: typed tag prefixes (`dataset:`, `arxiv:`, `license:`,
`language:`) become relations, and the `baseModels` field (models + relation type) becomes lineage.

## 3. Schema decisions

Tables: `author`, `task`, `library`, `license`, `tag`, `model`, `dataset`, `paper`, `model_tag`,
`model_dataset`, `model_lineage`, `model_paper`, `model_snapshot` (see `sql/schema/`).

1. **Integer surrogate keys.** InnoDB clusters rows on the primary key and copies the PK into every
   secondary-index entry and junction-table row. A `VARCHAR(128)` `org/name` key would inflate the
   large junction tables and every index; the natural id is kept as a `UNIQUE` column. `arxiv_id`
   stays a natural key because it is short and stable.
2. **Tags parsed into typed relations.** Only free-form tags live in `tag`/`model_tag`; noise tags
   (e.g. `region:us`) are dropped *(verify list from profiling)*.
3. **Lineage from `baseModels`**, with `relation` as an ENUM *(verify values)*; self-loops rejected by
   a CHECK constraint; unresolved parents dropped and counted in the transform report.
4. **Card metadata excluded** from the relational core (large, heterogeneous JSON); reserved for the
   depth component.
5. **`model_snapshot` thresholded** by all-time downloads so the table lands around 5-10M rows
   *(threshold from profiling)*.
6. **Baseline indexes = PK, UNIQUE, and FK indexes only.** Everything else is an experiment variant.

Known subtlety: InnoDB automatically indexes FK columns not covered by a leftmost prefix, and
secondary indexes include the PK. `fk_ml_parent` therefore yields an index behaving like
`(parent_model_id, child_model_id)`, so "who derives from X" is already indexed. Experiments that
need a no-index baseline make that index INVISIBLE for the variant (MySQL 8 permits this for an
FK-backing index; the optimizer ignores it while the constraint still uses it).

Second subtlety, observed while testing the runner: when a new index covers an implicitly created
FK index's columns as a leftmost prefix, InnoDB silently drops the implicit index, and the new index
can then no longer be dropped on its own ("needed in a foreign key constraint"). The experiment
runner detects this, records it in `environment.json`, and recreates the original index before
dropping the experiment index. Worth a sentence in the report.

## 4. Pipeline

`lineage-download` -> `lineage-profile` -> `lineage-transform` -> `lineage-schema` -> `lineage-load`

### Transform plan

1. Lookups: author, task, library, license, tag.
2. Entities: model, dataset, paper, assigning integer ids (hub_id -> id maps kept in DuckDB).
3. Links: model_tag, model_dataset, model_paper (template citations such as arXiv 1910.09700
   removed *(verify)*), model_lineage.
4. History: model_snapshot from weekly snapshots plus daily collector files.
5. Report: row counts and dropped-reference counts.

CSV contract with the loader: one `<table>.csv` per table, header = column names, written by
`modellineage.common.duck.copy_to_csv`. Loading uses `LOAD DATA LOCAL INFILE` with FK/unique checks off,
then `ANALYZE TABLE` and orphan checks. Secondary indexes for experiments are built after loading.

## 5. Query workload (draft)

| # | Question | Operations |
|---|---|---|
| Q1 | Top models for a task created since a date | selection, ORDER BY ... LIMIT |
| Q2 | Base models with the most derivatives, by relation | self-join, GROUP BY, ORDER BY |
| Q3 | Full family tree of a model | recursive CTE |
| Q4 | Datasets used to train the most models for a task | 3-way M:N join, aggregation |
| Q5 | Papers with the most downstream models (incl. derivatives) | multi-table join |
| Q6 | Authors dominating each task by downloads | large GROUP BY + sort |
| Q7 | Fastest-growing models over the last N weeks | snapshot self-join / window |
| Q8 | Top models in a given week | range on the second PK column |
| Q9 | Quantizers covering the most base models | join, GROUP BY, filter |
| Q10 | Model search by name substring | leading-wildcard LIKE (no B+ tree help) |
| Q11 | A given page of the likes leaderboard | ORDER BY with large OFFSET (deep pagination) |

## 6. Physical-design experiments

| Id | Query | Variants / conditions | Concepts |
|---|---|---|---|
| E1 | Q1 filter | index vs. none vs. histogram; common vs. rare task | selectivity, scan vs. index access |
| E2 | Q1 | (task_id, created_at) vs. (task_id, downloads_30d) vs. (downloads_30d, task_id) | composite column order, index-provided ordering, LIMIT early stop |
| E3 | Q2/Q3 | parent index present vs. absent (FK-free copy) | join algorithms (hash vs. index nested loop), recursive CTE cost |
| E4 | Q7/Q8 | PK (model_id, date) vs. added (date, model_id) | composite key order |
| E5 | Q11 | page 1 vs. deep page; sort_buffer_size variants; index on the sort key | top-k heap vs. external merge sort (`Sort_merge_passes`), when the optimizer ignores an ordering index |

## 7. Measurement protocol

* `innodb_buffer_pool_size` = 512M, deliberately smaller than the data (`docker/mysql/conf.d`).
* Report the median of repeated warm runs and, where relevant, cold first runs
  (`--cold-cmd "docker compose restart mysql"`).
* Record server settings and table sizes with every run (the runner writes `environment.json`).
* Timings on Docker Desktop include virtualization overhead; all runs use the same environment.

## 8. Depth component (undecided)

MongoDB (embedded documents, `$graphLookup` vs. recursive CTE) or a MySQL JSON column with an
indexed generated column.

## 9. User interface

Streamlit: pages generated from `sql/queries/`, plan viewer (TREE / ANALYZE), and an
index-visibility panel for live before/after demonstrations.

## 10. Open questions

1. Exact models-split columns and types.
2. `baseModels.relation` values, edge count, depth distribution.
3. Task skew and share of models without a task (E1 viability).
4. Resolution rates for `dataset:` and `arxiv:` references; template citations.
5. Weekly-snapshot layout and coverage (snapshot threshold).
6. Whether users and organizations can be distinguished.
7. Instructor confirmation: bulk snapshot + API enrichment counts as data acquisition.
