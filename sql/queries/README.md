# Workload queries (phase 4)

One file per query. The comment header is parsed by the experiment runner and the UI:

```sql
-- name: q01_top_models_for_task
-- question: Which models for a given task, created since a given date, are downloaded most?
-- param: task str text-generation
-- param: since date 2025-01-01
-- param: k int 20
SELECT ... WHERE t.name = %(task)s AND m.created_at >= %(since)s LIMIT %(k)s;
```

* `param` lines: `NAME TYPE [DEFAULT]`, where TYPE is `str`, `int`, `float`, or `date`.
* Placeholders use `%(name)s`; a literal `%` (e.g. in `LIKE`) must be written `%%`.
* Exactly one statement per file. Name files `qNN_<short_description>.sql`.
* Keep indexes out of these files; physical-design changes belong in experiment specs.
