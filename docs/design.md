# Design notes

Living record of the project's design decisions and the reasoning behind them. Sections map to
the proposal and final-report structure. Status: **v1** - schema finalized from profiling
hub-stats @ `e7b6edf225e320ec9b5bbea0eb9866dbc71860d7` (downloaded 2026-09-29).

## 1. Problem and scope

A relational database of open-model lineage - which models are fine-tuned, adapted, quantized, or
merged from which - together with the datasets and papers behind them and how their popularity
changes over time. The emphasis is database design, physical design, and query processing, per
the course guidelines (solo scope: appropriate indexes with before/after comparisons, and
explanations of representative execution plans).

## 2. Data sources

| Source | Role | Access |
|---|---|---|
| [cfahlgren1/hub-stats](https://huggingface.co/datasets/cfahlgren1/hub-stats) | Primary bulk snapshot: 3,102,731 models, 1,066,286 datasets, 101,983 papers | Parquet, pinned to a commit SHA (`lineage-download`) |
| [hfmlsoc/hub_weekly_snapshots](https://huggingface.co/datasets/hfmlsoc/hub_weekly_snapshots) | 113 weekly model snapshots (2024-07-24 to 2026-09-23) for popularity history | Only `_id`, `downloads`, `likes` read over HTTP (~60-70 MB of a 1.5 GB file per week) (`lineage-weekly`) |
| [Hugging Face Hub API](https://huggingface.co/docs/huggingface_hub/package_reference/hf_api) | Renamed-dataset resolution, missing papers (`lineage-enrich`); daily top-20k snapshots (`lineage-collect`, GitHub Actions) | `huggingface_hub`, ~1,000 calls / 5 min with a token |

Relationships are derived: typed tag prefixes (`dataset:`, `arxiv:`, `license:`) and the
`baseModels` field (parents + one relation per model).

## 3. Profiling findings that shaped the design

* **Scale.** 3.1M models, 738k authors, ~13M free-form tag links, and 887,410 cleaned lineage edges.
  The saved load report records about 2.83 GiB of table and secondary-index allocation,
  larger than the 512 MiB buffer pool. Individual queries can still use cached pages;
  measured buffer-pool reads show when a run required physical I/O.
* **Skew (good for selectivity experiments).** 65.7% of models have no task; `text-generation`
  covers 13.4% (416k), `graph-ml` 202, `table-to-text` 3. 43% of models had zero downloads in
  30 days (median 3, max 242M); 92% have zero likes. The top author owns 70k models.
* **Lineage.** Relations are exactly finetune / adapter / quantized / merge; a model's relation
  applies to all its parents. 98.4% of parent references resolve; 2,045 self-loops; the graph has
  **cycles** (longest-path computation did not converge). FLUX.1-dev has 43k direct children.
* **Template citation.** arXiv `1910.09700` appears on 396k models via the default model card.
* **Datasets.** 68% of `dataset:` references resolve directly; the rest are legacy names of
  datasets later moved under an organization (`glue`, `squad`, `imdb`) or builder placeholders
  (`imagefolder`, `generator`, `custom`).
* **Quirks.** 11 duplicate model ids; 29,579 models share the default `createdAt` 2022-03-02
  (repos predating creation-date tracking); 28,100 models have `lastModified < createdAt`;
  safetensors totals up to 3.9e16; ids up to 139 characters; tags up to 1,246 characters;
  529 multi-license records in raw profiling (514 models in the final transform);
  no `gated` field for models; no user-vs-organization flag.

## 4. Schema decisions (sql/schema/)

Tables: `author`, `task`, `library`, `license`, `tag`, `model`, `dataset`, `paper`, `model_tag`,
`model_dataset`, `model_lineage`, `model_paper`, `model_snapshot`.

1. **Integer surrogate keys.** InnoDB clusters rows on the PK and copies it into every secondary
   index entry and junction row; a `VARCHAR(160)` natural key would inflate the ~13M-row
   `model_tag` and every index. `hub_id` stays `UNIQUE`. `model_id` follows `created_at` order,
   as `AUTO_INCREMENT` would in a live system (so PK order correlates with creation time).
2. **Binary collation for identifiers** (`utf8mb4_0900_bin`). The default case- and
   accent-insensitive collation would equate `LoRA` and `lora` and break `UNIQUE` keys; `_bin`
   is exact and NO PAD (trailing spaces significant).
3. **`derivation` on `model`, not on `model_lineage`.** The relation is a property of the child
   alone, so storing it on the (child, parent) edge would be a partial-key dependency repeated
   for every parent of a merge. Q2 now joins the child model to read it.
4. **Tags.** Only free-form tags (<= 255 chars) are stored, with a heuristic `tag_type`
   (compat / format / training / task / library / language / other, `transform/rules.py`).
   Prefixed tags are either modeled as relations or dropped (`region:us` is on every model).
5. **Licenses.** One `license_id` per model: the first `license:` tag. The final transform
   reports 514 models with several license tags.
6. **Papers.** Template citation removed; version suffixes (`v2`) stripped; referenced papers
   missing from the bulk split are enriched via the API or kept as stub rows so every
   `model_paper` row resolves.
7. **Datasets.** References resolve directly, or through a renamed-dataset alias found via
   the API; builder placeholders are dropped. All outcomes are counted in the transform report.
8. **Lineage.** Parents resolve by stable object id first (survives renames), then by hub id;
   unresolved parents, self-loops, and duplicates dropped. Cycles are kept (real data), so
   recursive queries bound traversal depth. Q3 guards each path against revisits; Q5
   deduplicates each generation and counts each reached model once per paper.
9. **Snapshots.** The bulk threshold of >= 10,000 all-time downloads selects 50,016 models.
   The loaded history contains 4,301,993 observations across 113 weekly dates, with missing
   observations left absent. Weekly rows win over daily-collector rows for the same date.
10. **No CHECK on `last_modified >= created_at`** (28k real rows violate it); `param_count`
    above 1e13 set to NULL; 11 duplicate ids resolved to the latest `lastModified`.
11. **Baseline indexes = PK, UNIQUE, and FK indexes only.** Everything else is an experiment.

InnoDB subtleties observed while testing:

* An FK column not covered by a leftmost index prefix gets an implicit index; secondary indexes
  carry the PK, so `fk_ml_parent` behaves like `(parent_model_id, child_model_id)`. For a
  baseline without that access path, experiments make it INVISIBLE. The index remains stored
  and retains statistics; this does not simulate removing the index and its statistics.
* Adding an index that covers an implicit FK index's columns makes InnoDB silently drop the
  implicit one; the new index then cannot be dropped alone. The experiment runner detects this,
  records it, and recreates the original before cleanup.

## 5. Pipeline

`lineage-download` -> `lineage-profile` -> `lineage-enrich` -> `lineage-weekly` ->
`lineage-transform` -> `lineage-schema` -> `lineage-load`

The transform writes `data/processed/transform_report.md` (row counts and every cleaning count);
the loader writes `load_report.md` (rows, warnings, FK orphan checks, table and index sizes).
Saved copies of the reported outputs and input fingerprints are in [evidence/](evidence/README.md).

## 6. Query workload

Results and interpretation caveats are recorded in [query-findings.md](query-findings.md).

| # | Question | Operations | File |
|---|---|---|---|
| Q1 | Top models for a task created since a date | selection, ORDER BY ... LIMIT | `q01` |
| Q2 | Base models with the most derivatives, by derivation | 3-table join, GROUP BY, ORDER BY | `q02` |
| Q3 | All descendants of a model and their generation | recursive CTE with cycle guard | `q03` |
| Q4 | Datasets linked to the most models for a task | M:N join, aggregation | `q04` |
| Q5 | Papers with the most directly citing and downstream models | bounded recursive CTE, DISTINCT, aggregation | `q05` |
| Q6 | Top authors within each task by downloads | GROUP BY, window ranking, sort | `q06` |
| Q7 | Largest increase in rolling 30-day downloads over N weeks | snapshot self-join, filter, sort | `q07` |
| Q8 | Top models on a snapshot date | range on the second PK column, sort | `q08` |
| Q9 | Quantizers covering the most base models | join, DISTINCT counts, GROUP BY | `q09` |
| Q10 | Model search by name substring | leading-wildcard LIKE (no fixed prefix) | `q10` |
| Q11 | A given page of the likes leaderboard | ORDER BY with large OFFSET | `q11` |

Ranked results use the relevant entity ID as a final tie-breaker. Q3 includes the selected root
at generation zero and reports each descendant once at its shortest depth within the requested bound.

Q4 counts declared model–dataset links after filtering the models by task. The junction primary
key ensures a model contributes once to each linked dataset. Models can contribute to several
datasets, and zero-download models still count. Unlinked datasets are omitted.

Q5 starts from all direct model–paper citations and follows parent-to-child lineage edges up
to `max_depth` generations (default two). Depth zero gives direct citations only; negative
depths return no rows. Each paper–model pair counts once, even when several citing models,
merge paths, or cycles reach it. A directly citing model always counts as direct, so
`direct_models + downstream_models = total_models`. Uncited papers are omitted; cited stubs
with missing titles remain eligible. Ties use the binary arXiv ID in descending order.

`UNION DISTINCT` removes duplicate paper–model–depth rows before each expansion. A model
can recur at a later depth through a cycle, but the depth bound terminates traversal and the
final minimum depth prevents double counting. This avoids enumerating every path. The query
still expands all papers before ranking; larger depths can be expensive. Reach through
lineage is an association, not evidence that a descendant independently cites or uses a paper.

Q6 sums current 30-day model downloads by task and author, then assigns row numbers within each
task. `k` caps the number of authors per task, even when totals tie; author ID breaks ties.
Models without a task and authors without models are excluded. Zero-download authors remain
eligible. Tasks are displayed by name, with authors in rank order within each task.

Q7 compares `as_of` with exactly N calendar weeks earlier and ranks positive absolute increases.
It requires both observations for each model, accepts a zero starting count, and excludes flat
or declining models. This measures a change in rolling 30-day downloads, not the number of
downloads during those N weeks. A nonpositive week count returns no rows; the app requires at
least one week.

Q8 uses downloads and likes from the requested date rather than the current model metadata.
Both snapshot queries cover the tracked cohort defined in section 4. Unavailable dates return
no results; neither query substitutes a nearby date. Defaults use September 23, 2026, the last
date in the pinned history, with a four-week comparison for Q7.

Q9 groups quantized child models by their publishing author. Coverage counts distinct resolved
direct parents; several quantizations of one parent count once toward coverage. The displayed
quantized-model count also deduplicates children with several parents. Models without resolved
parents and other derivation types are omitted.

Q10 matches a literal fragment anywhere in the full Hub ID, using its case-sensitive binary
collation. `%`, `_`, `!`, and backslashes are treated as input characters. An empty fragment
returns no rows. Results are ranked by 30-day downloads, then model ID. The leading wildcard
leaves no fixed prefix for a B+ tree range lookup.

## 7. Physical-design experiments

| Id | Query | Variants / conditions | Concepts |
|---|---|---|---|
| E1 | Q1 filter variants | task index visible vs. invisible vs. invisible with histogram; common, rare, and NULL tasks | selectivity, scan vs. index access, cardinality estimates |
| E2 | Q1 | (task_id, created_at) vs. (task_id, downloads_30d) vs. (downloads_30d, task_id) | composite column order, index-provided ordering, LIMIT early stop |
| E3 | Q2/Q3 | parent index visible vs. invisible; small vs. huge family (FLUX.1-dev) | hash vs. index nested-loop join, recursive CTE cost |
| E4 | Q7/Q8 | PK (model_id, date) vs. added (date, model_id) | composite key order |
| E5 | Q11 | page 1 vs. deep page; sort_buffer_size; index on the sort key | top-k heap vs. external merge sort, when the optimizer ignores an ordering index |

E5 has been run at three sort-buffer sizes and with an ordering index. First-page sorts
use a small priority queue; deep pages spill at every tested buffer size. The index avoids
sorting on page one, while MySQL chooses a scan and sort for the deep page. Traces, costs,
validation, and confirmation measurements are in
[`experiments/e5_leaderboard_sorting.md`](../experiments/e5_leaderboard_sorting.md).

E3 has been run for Q2's global aggregate and Q3's small/large families at depth two. Q2
keeps nested-loop model lookups in both designs; Q3 switches from parent-index lookups to
a hash join with repeated full lineage scans when that index is hidden. Results, raw
timings, validation, and reverse-order checks are in
[`experiments/e3_lineage_joins.md`](../experiments/e3_lineage_joins.md).

E1 has been run with filter-only queries, including a separate NULL-task query. The rare task
benefits strongly from its index; the majority NULL group is faster with a table scan. The
histogram improves the NULL estimate while equality estimates remain uniform with the index
hidden. Specs, validation, and analysis are in
[`experiments/e1_selectivity.md`](../experiments/e1_selectivity.md).

E4 has been run for both snapshot queries. The date-first secondary index reduced the scan
from the full snapshot table to one date's rows; both queries still sort their rankings.
Specs, timings, validation, index costs, and plan explanations are in
[`experiments/e4_snapshot_key_order.md`](../experiments/e4_snapshot_key_order.md).

## 8. Measurement protocol

* `innodb_buffer_pool_size` = 512M, deliberately smaller than the data (`docker/mysql/conf.d`).
* Median of repeated warm runs. `--cold-cmd "docker compose restart mysql"` records a first run
  after a restart; buffer-pool restoration and the operating-system cache affect its meaning.
* The runner records server settings and table-row estimates with every run (`environment.json`).
  Exact counts and table/index sizes are recorded in the load report.
* Docker on macOS adds virtualization I/O overhead; all runs use the same environment.

## 9. Additional database depth

The completed project uses MySQL throughout. E1–E5 provide the additional depth through
selectivity and histogram diagnostics, recursive join comparisons, snapshot access paths,
and external-sort analysis. No MongoDB, Firebase, or JSON-column component was implemented.

## 10. User interface

Streamlit: an overview introduces the dataset, clickable starting cards, and a query map linking to each page. Grouped sidebar
links lead to query pages generated from `sql/queries/`, with readable titles, input labels,
and notes on how to interpret each result. Inputs, results, SQL, and plans (TREE / ANALYZE)
have separate visible sections. Long SQL and plan output scroll within bounded blocks.
The Index Comparisons page covers all eight E1–E5 specs and their 15 conditions (41 cells).
Recorded timings and plans load without a database connection. Live runs reuse the experiment
runner with one warm-up and seven measured executions per design, in spec order. Complete
ordered answers are checked after each fetch, outside query timing. Demo indexes are hidden
during the comparison to preserve the baseline; an advisory lock prevents concurrent app
comparisons. Indexes, visibility, histogram distributions, and session settings are restored
after success or failure. Restoring a histogram refreshes its MySQL timestamp. Plans and
setup costs are collected outside query timing. Recorded evidence and live verification
are labeled separately. The chart, explanation, SQL, design changes, and plans stay visible;
timing tables, counters, answers, and setup records are grouped under Run Details. The scenario
selector and recorded-run button appear only when needed. Failed reruns preserve the last
successful result.
Inputs persist across pages, and results are hidden when the selected inputs change. Section colors are applied to text in sidebar headings, overview links, and page labels.
The sidebar uses Streamlit page links while native navigation handles routing and page state.
Descriptions separate the purpose of a query from its counting rules and limits.
A Query Structure table above each SQL block describes the query type, filters, joins,
aggregation, advanced SQL, and ordering and limits. These profiles are curated alongside the
page descriptions in `src/modellineage/app/catalog.py`; they describe SQL structure rather
than the optimizer's chosen physical plan.

The **How It Works** page directly below **Overview** in the sidebar explains sources, relational storage, parameter binding,
SQL execution, plans, and measurement limits. A four-step flow introduces collection,
storage, querying, and inspection. A short example displays the actual Q8 SQL and defaults;
plan comparisons and a timing table explain the outputs. Code and evidence paths remain
available as optional detail.

The demo launcher prepares date-first snapshot and leaderboard-ordering indexes from a
dedicated experiment spec, then restores indexes and prior visibility when the app stops.
Readiness and interruption-recovery commands are documented in [demo.md](demo.md).
