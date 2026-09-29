# data/ (generated, not committed)

Everything here is produced by the pipeline and can be regenerated:

| Path | Produced by | Contents |
|---|---|---|
| `raw/hub-stats/` | `lineage-download` | pinned Parquet snapshot + `manifest.json` (commit SHA) |
| `raw/weekly/` | `lineage-profile` | sample weekly-snapshot file |
| `raw/collector/` | `lineage-collect` | daily top-N API snapshots (`YYYY-MM-DD.parquet`) |
| `interim/` | profiling / transform | DuckDB spill files and intermediate tables |
| `processed/` | `lineage-transform`, `lineage-load` | one CSV per MySQL table, `load_report.md` |
| `profiling/` | `lineage-profile` | `profile_report.md` |
