# Database Design

The database connects Hugging Face models to their authors, parent models, datasets,
papers, tags, and download history. The [ER diagram](figures/model-lineage-er.png) shows
the relationships; [sql/schema/](../sql/schema/) contains the table definitions.

## Data Sources

- [hub-stats](https://huggingface.co/datasets/cfahlgren1/hub-stats) supplies bulk model,
  dataset, and paper metadata. The project uses revision
  `e7b6edf225e320ec9b5bbea0eb9866dbc71860d7`, downloaded September 29, 2026.
- [Weekly Hub snapshots](https://huggingface.co/datasets/hfmlsoc/hub_weekly_snapshots)
  supply 113 historical dates, from July 24, 2024 through September 23, 2026.
- The [Hub API](https://huggingface.co/docs/huggingface_hub/package_reference/hf_api)
  resolves renamed datasets and fills missing paper details. A separate daily collector
  saves the top 20,000 models; its uploaded files must be downloaded before local loading.

The [transform report](evidence/transform-report.md) records cleaning counts.
The [load report](evidence/load-report.md) records table sizes, warnings, and foreign-key checks.

## Schema Decisions

- **Integer keys:** models, datasets, authors, and lookup tables use compact surrogate keys.
  InnoDB includes the primary key in secondary indexes, so short keys also reduce the size
  of the 13 million model–tag links. Hub identifiers remain unique.
- **Exact identifiers:** `utf8mb4_0900_bin` keeps case differences and trailing spaces
  significant. Names such as `LoRA` and `lora` remain distinct.
- **Model attributes:** each model has at most one task, library, and selected license.
  Missing values remain NULL. Repeated names live in lookup tables.
- **Relationships:** junction tables store model–dataset, model–paper, model–tag, and
  child–parent links. Their primary keys prevent duplicate pairs; foreign keys require
  existing endpoints.
- **Derivation type:** the source supplies one type per child, including merged models
  with several parents. It belongs on `model`, rather than being repeated on every edge.
- **History:** `(model_id, snapshot_date)` identifies an observation and supports per-model
  history. E4 adds a date-first index for rankings across models on one date.
- **Baseline indexes:** the schema contains only primary, unique, and foreign-key indexes.
  Additional indexes are defined in [experiment specs](../experiments/specs/).

## Cleaning Rules

The transform keeps the latest modification record for duplicate model IDs and the first
license tag when several are present. Implausible parameter counts become NULL. Source
date inconsistencies are retained because the correct dates are unknown.

Typed tags become attributes or relationships. Free-form tags have their own table;
loading-script placeholders and unresolved dataset references are omitted. Dataset aliases
can resolve through API enrichment. The default model-card citation `1910.09700` is removed.
Missing cited papers are enriched where possible or retained as stub rows.

Lineage parents resolve by stable object ID, then Hub identifier. Unresolved parents and
self-loops are dropped. Other cycles remain, so Q3 guards each traversal path and Q5
expands distinct generations within a depth bound.

History tracks 50,016 models selected by at least 10,000 all-time downloads in the bulk
snapshot. Missing observations remain absent. Weekly observations take precedence over
collector rows for the same model and date. These rankings describe that selected cohort.

The rules are implemented in [transform/rules.py](../src/modellineage/transform/rules.py)
and [transform/build_tables.py](../src/modellineage/transform/build_tables.py).

## Index Experiments

InnoDB creates an index when a foreign key lacks a suitable leftmost index prefix.
For example, the parent-lineage index also carries the child primary-key column.
Hiding this index removes an access path while retaining its storage and statistics.

A new covering index can replace an implicit foreign-key index. The runner records that
replacement and restores the original index before removing the experimental one. It also
restores index visibility, session settings, and histogram distributions; importing a
histogram refreshes its MySQL timestamp.

See the [experiment guide](../experiments/README.md) for measurements and plans,
[query findings](query-findings.md) for result interpretation, and
[evidence guide](evidence/README.md) for saved inputs and validation records.
