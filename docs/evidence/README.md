# Data and Validation Evidence

These files preserve the reports and checks behind the project findings. They describe
the saved database, rather than current Hub statistics. Read the reports here or download
the PDFs to view alongside the app.

## Transform and Load Reports

| Report | Markdown | PDF |
|---|---|---|
| Transformation | [Cleaning decisions and output counts](transform-report.md) | [Transform report](Model-Lineage-Transform-Report.pdf) |
| Loading | [Rows, warnings, foreign keys, and storage](load-report.md) | [Load report](Model-Lineage-Load-Report.pdf) |

The database has **24,000,653 rows in 13 tables**, including 3,102,720 models,
887,410 lineage edges, and 4,301,993 historical observations. The saved load completed
with zero warnings and zero orphans across all 14 foreign keys. Storage figures are
InnoDB allocation estimates, not the size of the Docker volume. The Markdown load report
shows its source directory relative to the repository; its measurements are unchanged.

The [ER diagram](../figures/model-lineage-er.png) shows the conceptual relationships.
The [baseline DDL](../../sql/schema/) defines the implemented tables, keys, and constraints.
Additional indexes belong to experiment specs.
The database validation record includes a December 8 recheck confirming the same row
counts and baseline indexes, with zero orphans across all 14 foreign keys.

## Saved Full-Data Checks

| Record | Coverage |
|---|---|
| [Database validation](database-validation.json) | Counts, schema and indexes, 14 foreign-key checks, snapshot coverage, and server settings |
| [Q1, Q2, Q3, Q11](core-query-verification.json) | Four default answers compared with independent references |
| [Q4 and Q6](q04-q06-verification.json) | 66 cases, including task coverage and ranking boundaries |
| [Q5](q05-verification.json) | 14 cases covering depth and limit boundaries, including complete cited-paper rankings |
| [Q7 and Q8](q07-q08-verification.json) | 15 cases covering dates, exact comparison endpoints, and empty results |
| [Q9 and Q10](q09-q10-verification.json) | 27 cases covering distinct-parent counts and literal substring search |

These are archived full-data checks from implementation. References used the saved CSVs
through DuckDB or Python, including a breadth-first traversal for Q5. The records retain
parameters, match results, and, where collected, ordered-answer hashes, SQL, plans, and
index-restoration checks. The four-query record contains only a compact result summary.

The one-time reference scripts are not part of the automated test suite. These records
document their results; they do not rerun them. Elapsed times here are diagnostic
observations, not controlled benchmarks. See [query findings](../query-findings.md) for
results and interpretation limits.

Current regression tests use small synthetic fixtures to check cleaning, loading, query
semantics, experiment cleanup, and app behavior:

```bash
make lint
make test
MODELLINEAGE_TEST_MYSQL=1 make test
```

The last command requires local MySQL and includes database tests that are otherwise
skipped. Neither fixture tests nor full-data answer comparisons establish that the
source metadata is true.

## Experiment Evidence

The [experiment guide](../../experiments/README.md) links E1–E5 results. Each saved run
includes its spec, timing summary, plans, and server settings. Validation and confirmation
files retain additional checks where collected. Results cover eight experiment specs,
15 scenarios, and 41 design/scenario cells.

The app's **Index Comparisons** page presents these bundles without a database connection.
Live comparisons require the loaded database and check complete ordered answers across
designs. New timings depend on hardware, caches, server settings, and other activity.

## Input Provenance and Reproduction

[input-manifest.json](input-manifest.json) records sizes and SHA-256 hashes for the retained
bulk, weekly, and enrichment inputs. The fingerprints were recorded on December 8, 2026;
they identify saved files and do not establish missing acquisition provenance.

- Bulk: [cfahlgren1/hub-stats](https://huggingface.co/datasets/cfahlgren1/hub-stats),
  revision `e7b6edf225e320ec9b5bbea0eb9866dbc71860d7`, downloaded September 29, 2026.
- History: [hfmlsoc/hub_weekly_snapshots](https://huggingface.co/datasets/hfmlsoc/hub_weekly_snapshots),
  113 retained slim files from July 24, 2024 through September 23, 2026.
- Enrichment: saved dataset aliases and paper details from the
  [Hugging Face Hub API](https://huggingface.co/docs/huggingface_hub/package_reference/hf_api).
- Measurements: MySQL 8.4.11 in Docker on macOS, with a 512 MiB InnoDB buffer pool.
  Each experiment's `environment.json` preserves its server settings.

The bulk source is pinned. Original weekly slim files lack a durable source-revision
manifest, and API responses can change. Fingerprints cannot recover those missing revisions.
`make weekly` also discovers dates currently available at the source, so a new acquisition
may extend beyond the reported history.

Reproducing the same database requires the retained inputs identified by these fingerprints,
or matching source files, followed by the transform, schema, and load commands in the
[README](../../README.md). Raw Parquet, processed CSVs, credentials, and the MySQL volume
stay outside GitHub. The repository contains code, input fingerprints, reports, and saved
experiment evidence; it does not contain a database dump or a complete input archive.
