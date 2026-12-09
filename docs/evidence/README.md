# Data and Validation Evidence

These reports and checks support the project findings. They describe the saved database,
not current Hub statistics.

## Transform and Load Reports

| Report | Markdown | PDF |
|---|---|---|
| Transformation | [Cleaning decisions and output counts](transform-report.md) | [Transform report](Model-Lineage-Transform-Report.pdf) |
| Loading | [Rows, warnings, foreign keys, and storage](load-report.md) | [Load report](Model-Lineage-Load-Report.pdf) |

The database has 24,000,653 rows in 13 tables, including 3,102,720 models and 4,301,993
historical observations. The load recorded zero warnings and zero foreign-key orphans.
A December 8 recheck confirmed the counts and baseline indexes, with zero orphans across
all 14 foreign keys. Storage figures are InnoDB allocation estimates.

The [ER diagram](../figures/model-lineage-er.png) and [DDL](../../sql/schema/) describe the schema.

## Saved Query Checks

| Record | Coverage |
|---|---|
| [Database validation](database-validation.json) | Counts, schema, indexes, foreign keys, snapshot coverage, and server settings |
| [Q1, Q2, Q3, Q11](core-query-verification.json) | Four default answers compared with independent references |
| [Q4 and Q6](q04-q06-verification.json) | 66 cases covering tasks and ranking boundaries |
| [Q5](q05-verification.json) | 14 cases covering depth, limits, and complete paper rankings |
| [Q7 and Q8](q07-q08-verification.json) | 15 cases covering dates, exact endpoints, and empty results |
| [Q9 and Q10](q09-q10-verification.json) | 27 cases covering distinct-parent counts and literal search |

References used saved CSVs through DuckDB or Python, including breadth-first traversal
for Q5. Records contain parameters, match results, and, where retained, ordered-answer
hashes, SQL, plans, and cleanup checks. The four-query record is a compact pass/fail summary.
These are archived checks; their one-time reference scripts are not included in the test
suite. Elapsed times here are diagnostic observations, not controlled benchmarks.

Automated tests use small fixtures to check cleaning, loading, SQL behavior, experiment
cleanup, and the app. Run them from the project root:

```bash
make lint
make test
MODELLINEAGE_TEST_MYSQL=1 make test
```

The last command includes database tests that are otherwise skipped. Answer checks do
not establish the truth of the source metadata. See [query findings](../query-findings.md)
for interpretation and the [experiment guide](../../experiments/README.md) for timing evidence.

## Input Provenance

[input-manifest.json](input-manifest.json) contains sizes and SHA-256 hashes for retained
bulk, weekly, and enrichment files. These fingerprints were recorded on December 8, 2026.

- Bulk: [hub-stats](https://huggingface.co/datasets/cfahlgren1/hub-stats), revision
  `e7b6edf225e320ec9b5bbea0eb9866dbc71860d7`, downloaded September 29, 2026.
- History: [weekly snapshots](https://huggingface.co/datasets/hfmlsoc/hub_weekly_snapshots),
  113 slim files from July 24, 2024 through September 23, 2026.
- Enrichment: saved dataset aliases and paper details from the
  [Hub API](https://huggingface.co/docs/huggingface_hub/package_reference/hf_api).

The original weekly files lack a durable source-revision manifest. Hashes identify those
files but cannot recover missing revisions. API responses can change, and new weekly
acquisition may include later dates. Exact reproduction needs matching retained inputs.

Raw files, processed CSVs, credentials, and the MySQL volume stay outside GitHub. Follow
the [README](../../README.md) to rebuild; the repository includes input fingerprints and
saved evidence, not a database dump or a complete input archive. Experiments used MySQL
8.4.11 with a 512 MiB buffer pool; each run retains its settings in `environment.json`.
