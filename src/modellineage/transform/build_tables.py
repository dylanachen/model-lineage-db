"""Phase 2 - transform the raw snapshot into one loader-ready CSV per MySQL table.

    lineage-transform                   # all tables -> data/processed/*.csv + transform_report.md

Inputs (all local; nothing is downloaded here)
    data/raw/hub-stats/        pinned snapshot (lineage-download)
    data/raw/enrichment/       optional: dataset_aliases.parquet, papers.parquet (lineage-enrich)
    data/raw/weekly/slim/      optional: weekly popularity history (lineage-weekly)
    data/raw/collector/        optional: daily API snapshots (lineage-collect)

Output contract (checked by `modellineage.database.load_tables`)
    * `<table>.csv` per table; header = MySQL column names; written by `duck.copy_to_csv`
    * integer surrogate keys assigned here, so every foreign key already resolves
    * timestamps formatted `YYYY-MM-DD HH:MM:SS`

Every cleaning rule lives in `transform/rules.py`; every row dropped is counted in the report.
"""

from __future__ import annotations

import argparse
import datetime as dt
from pathlib import Path

import duckdb

from modellineage.common import duck, hub
from modellineage.common.config import load_settings
from modellineage.common.duck import literal
from modellineage.common.log import get_logger
from modellineage.common.markdown import table as md_table
from modellineage.transform import rules

log = get_logger(__name__)

REQUIRED_MODEL_COLUMNS = (
    "_id",
    "id",
    "author",
    "pipeline_tag",
    "library_name",
    "createdAt",
    "lastModified",
    "downloads",
    "downloadsAllTime",
    "likes",
    "safetensors",
    "tags",
    "baseModels",
)
TS = "'%Y-%m-%d %H:%M:%S'"


def _in(values) -> str:
    return "(" + ", ".join(literal(v) for v in sorted(values)) + ")"


class Transform:
    """Stages tables in DuckDB, writes CSVs, and accumulates report counts."""

    def __init__(self, con: duckdb.DuckDBPyConnection, out_dir: Path) -> None:
        self.con, self.out_dir = con, out_dir
        self.rows: dict[str, int] = {}
        self.notes: list[tuple[str, str, int]] = []  # (area, what, count)

    def q(self, sql: str) -> None:
        self.con.execute(sql)

    def n(self, sql: str) -> int:
        return self.con.execute(sql).fetchone()[0] or 0

    def note(self, area: str, what: str, count: int) -> None:
        self.notes.append((area, what, count))
        log.info("  %-9s %-58s %12s", area, what, f"{count:,}")

    def write(self, table: str, select_sql: str) -> None:
        self.rows[table] = duck.copy_to_csv(self.con, select_sql, self.out_dir / f"{table}.csv")
        log.info("%-15s %12s rows", table, f"{self.rows[table]:,}")


# ------------------------------------------------------------------------------ staging


def stage_models(t: Transform) -> None:
    """Deduplicated models with chronological surrogate ids (mimics AUTO_INCREMENT order)."""
    present = {r[0] for r in t.con.execute("DESCRIBE models").fetchall()}
    missing = [c for c in REQUIRED_MODEL_COLUMNS if c not in present]
    if missing:
        raise SystemExit(f"models snapshot lacks required columns {missing}; re-run profiling")
    t.q(f"""CREATE OR REPLACE TABLE mm AS
        SELECT row_number() OVER (ORDER BY created_at, hub_id) AS model_id, * EXCLUDE (rn)
        FROM (SELECT _id AS object_id, id AS hub_id, author, pipeline_tag, library_name,
                     createdAt AS created_at, lastModified AS last_modified,
                     coalesce(downloads, 0) AS downloads_30d,
                     coalesce(downloadsAllTime, 0) AS downloads_all_time,
                     coalesce(likes, 0) AS likes,
                     struct_extract(safetensors, 'total') AS param_total, tags, baseModels,
                     row_number() OVER (PARTITION BY id ORDER BY lastModified DESC, _id) AS rn
              FROM models)
        WHERE rn = 1 AND length(hub_id) <= {rules.MAX_HUB_ID_LEN}""")
    total, distinct = (
        t.n("SELECT count(*) FROM models"),
        t.n("SELECT count(DISTINCT id) FROM models"),
    )
    t.note("model", "duplicate ids removed (kept latest lastModified)", total - distinct)
    t.note(
        "model",
        "ids longer than the column limit dropped",
        distinct - t.n("SELECT count(*) FROM mm"),
    )


def stage_tags(t: Transform) -> None:
    """One row per (model, tag) with its list position and parsed prefix/value."""
    t.q("""CREATE OR REPLACE TABLE mt AS
        SELECT model_id, tag, pos,
               CASE WHEN contains(tag, ':') THEN split_part(tag, ':', 1) ELSE '' END AS prefix,
               CASE WHEN contains(tag, ':') THEN substr(tag, length(split_part(tag, ':', 1)) + 2)
                    ELSE tag END AS val
        FROM (SELECT model_id, unnest(tags) AS tag, generate_subscripts(tags, 1) AS pos FROM mm)""")


def stage_datasets(t: Transform) -> None:
    t.q(f"""CREATE OR REPLACE TABLE dd AS
        SELECT row_number() OVER (ORDER BY created_at, hub_id) AS dataset_id, * EXCLUDE (rn)
        FROM (SELECT id AS hub_id, author, createdAt AS created_at,
                     coalesce(downloads, 0) AS downloads_30d,
                     coalesce(downloadsAllTime, 0) AS downloads_all_time,
                     coalesce(likes, 0) AS likes,
                     row_number() OVER (PARTITION BY id ORDER BY lastModified DESC, _id) AS rn
              FROM datasets)
        WHERE rn = 1 AND length(hub_id) <= {rules.MAX_HUB_ID_LEN}""")


# ------------------------------------------------------------------------------ tables


def build_lookups(t: Transform) -> None:
    lim = rules.MAX_NAME_LEN
    t.q(f"""CREATE OR REPLACE TABLE author_t AS
        SELECT row_number() OVER (ORDER BY handle) AS author_id, handle
        FROM (SELECT author AS handle FROM mm UNION SELECT author FROM dd)
        WHERE handle IS NOT NULL AND length(handle) <= {lim}""")
    for table, column in (("task_t", "pipeline_tag"), ("library_t", "library_name")):
        t.q(f"""CREATE OR REPLACE TABLE {table} AS
            SELECT row_number() OVER (ORDER BY name) AS id, name
            FROM (SELECT DISTINCT {column} AS name FROM mm
                  WHERE {column} IS NOT NULL AND length({column}) <= {lim})""")
    t.q(f"""CREATE OR REPLACE TABLE model_license AS
        SELECT model_id, arg_min(val, pos) AS license FROM mt
        WHERE prefix = 'license' AND length(val) <= {lim} GROUP BY model_id""")
    t.note(
        "model",
        "models with several license tags (first one kept)",
        t.n(
            "SELECT count(*) FROM (SELECT model_id FROM mt WHERE prefix = 'license' "
            "GROUP BY model_id HAVING count(*) > 1)"
        ),
    )
    t.q("""CREATE OR REPLACE TABLE license_t AS
        SELECT row_number() OVER (ORDER BY name) AS id, name
        FROM (SELECT DISTINCT license AS name FROM model_license)""")

    t.write("author", "SELECT author_id, handle FROM author_t")
    t.write("task", "SELECT id AS task_id, name FROM task_t")
    t.write("library", "SELECT id AS library_id, name FROM library_t")
    t.write("license", "SELECT id AS license_id, name FROM license_t")


def build_model(t: Transform) -> None:
    relation = "struct_extract(m.baseModels, 'relation')"
    t.write(
        "model",
        f"""
        SELECT m.model_id, m.hub_id, a.author_id, tk.id AS task_id, lb.id AS library_id,
               li.id AS license_id,
               CASE WHEN {relation} IN {_in(rules.DERIVATIONS)} THEN {relation} END AS derivation,
               strftime(m.created_at, {TS}) AS created_at,
               strftime(m.last_modified, {TS}) AS last_modified,
               m.downloads_30d, m.downloads_all_time, m.likes,
               CASE WHEN m.param_total BETWEEN 1 AND {rules.MAX_PARAM_COUNT}
                    THEN m.param_total END AS param_count
        FROM mm m
        JOIN author_t a ON a.handle = m.author
        LEFT JOIN task_t tk ON tk.name = m.pipeline_tag
        LEFT JOIN library_t lb ON lb.name = m.library_name
        LEFT JOIN model_license ml ON ml.model_id = m.model_id
        LEFT JOIN license_t li ON li.name = ml.license""",
    )
    t.note(
        "model",
        "parameter counts nulled as implausible",
        t.n(
            f"SELECT count(*) FROM mm WHERE param_total > {rules.MAX_PARAM_COUNT} "
            "OR param_total < 1"
        ),
    )
    t.note(
        "model",
        "createdAt on the legacy default date 2022-03-02 (kept)",
        t.n("SELECT count(*) FROM mm WHERE created_at::DATE = DATE '2022-03-02'"),
    )
    t.note(
        "model",
        "lastModified earlier than createdAt (kept)",
        t.n("SELECT count(*) FROM mm WHERE last_modified < created_at"),
    )


def build_dataset(t: Transform) -> None:
    t.write(
        "dataset",
        f"""
        SELECT d.dataset_id, d.hub_id, a.author_id, strftime(d.created_at, {TS}) AS created_at,
               d.downloads_30d, d.downloads_all_time, d.likes
        FROM dd d JOIN author_t a ON a.handle = d.author""",
    )


def build_tags(t: Transform) -> None:
    t.q(f"""CREATE OR REPLACE TABLE tag_t AS
        SELECT row_number() OVER (ORDER BY name) AS tag_id, name,
               {rules.tag_type_sql("name", "task_t", "library_t")} AS tag_type
        FROM (SELECT DISTINCT tag AS name FROM mt
              WHERE prefix = '' AND length(tag) <= {rules.MAX_TAG_LEN})""")
    t.note(
        "tag",
        "distinct free-form tags longer than the column limit dropped",
        t.n(
            f"SELECT count(DISTINCT tag) FROM mt WHERE prefix = '' "
            f"AND length(tag) > {rules.MAX_TAG_LEN}"
        ),
    )
    t.note(
        "tag",
        "prefixed tag rows not stored as tags (modeled or noise)",
        t.n("SELECT count(*) FROM mt WHERE prefix <> ''"),
    )
    t.write("tag", "SELECT tag_id, name, tag_type FROM tag_t")
    t.write(
        "model_tag",
        """SELECT DISTINCT mt.model_id, g.tag_id
                            FROM mt JOIN tag_t g ON g.name = mt.tag WHERE mt.prefix = ''""",
    )


def build_papers(t: Transform, enrichment_dir: Path) -> None:
    lim = rules.MAX_ARXIV_ID_LEN
    t.q(f"""CREATE OR REPLACE TABLE ref_arxiv AS
        SELECT DISTINCT model_id, regexp_replace(val, 'v[0-9]+$', '') AS arxiv_id
        FROM mt WHERE prefix = 'arxiv' AND length(val) <= {lim}""")
    template = _in(rules.TEMPLATE_ARXIV_IDS)
    t.note(
        "paper",
        "template citation rows removed (1910.09700)",
        t.n(f"SELECT count(*) FROM ref_arxiv WHERE arxiv_id IN {template}"),
    )
    t.q(f"DELETE FROM ref_arxiv WHERE arxiv_id IN {template}")

    views = {r[0] for r in t.con.execute("SHOW TABLES").fetchall()}
    sources = []
    if "papers" in views:
        sources.append("""SELECT CAST(id AS VARCHAR) AS arxiv_id, CAST(title AS VARCHAR) AS title,
                                 CAST(publishedAt AS DATE) AS published_at,
                                 CAST(upvotes AS BIGINT) AS upvotes,
                                 CAST(githubRepo AS VARCHAR) AS github_repo, 1 AS priority
                          FROM papers""")
    enriched = enrichment_dir / "papers.parquet"
    if enriched.is_file():
        sources.append(f"""SELECT CAST(arxiv_id AS VARCHAR) AS arxiv_id,
                                  CAST(title AS VARCHAR) AS title,
                                  CAST(published_at AS DATE) AS published_at,
                                  CAST(upvotes AS BIGINT) AS upvotes,
                                  CAST(github_repo AS VARCHAR) AS github_repo, 2 AS priority
                           FROM read_parquet({literal(enriched.as_posix())})""")
    sources.append("""SELECT DISTINCT arxiv_id, NULL::VARCHAR AS title, NULL::DATE AS published_at,
                             NULL::BIGINT AS upvotes, NULL::VARCHAR AS github_repo, 3 AS priority
                      FROM ref_arxiv""")
    t.q(f"""CREATE OR REPLACE TABLE paper_t AS
        SELECT arxiv_id, arg_min(title, priority) AS title,
               arg_min(published_at, priority) AS published_at,
               arg_min(upvotes, priority) AS upvotes,
               arg_min(github_repo, priority) AS github_repo, min(priority) AS source
        FROM ({" UNION ALL ".join(sources)})
        WHERE arxiv_id IS NOT NULL AND length(arxiv_id) <= {lim}
        GROUP BY arxiv_id""")
    t.note(
        "paper",
        "referenced papers filled from API enrichment",
        t.n("SELECT count(*) FROM paper_t WHERE source = 2"),
    )
    t.note(
        "paper",
        "referenced papers without details (stub rows)",
        t.n("SELECT count(*) FROM paper_t WHERE source = 3"),
    )
    t.write(
        "paper",
        """SELECT arxiv_id, left(title, 512) AS title, published_at, upvotes,
                               CASE WHEN length(github_repo) <= 255 THEN github_repo END
                                 AS github_repo
                        FROM paper_t""",
    )
    t.write("model_paper", "SELECT model_id, arxiv_id FROM ref_arxiv")


def build_model_dataset(t: Transform, enrichment_dir: Path) -> None:
    aliases = enrichment_dir / "dataset_aliases.parquet"
    alias_sql = (
        f"SELECT CAST(alias AS VARCHAR) AS alias, CAST(canonical AS VARCHAR) AS canonical "
        f"FROM read_parquet({literal(aliases.as_posix())}) "
        "WHERE canonical IS NOT NULL"
        if aliases.is_file()
        else "SELECT NULL::VARCHAR AS alias, NULL::VARCHAR AS canonical WHERE false"
    )
    t.q(f"""CREATE OR REPLACE TABLE ref_ds AS
        SELECT r.model_id, r.ref, d1.dataset_id AS direct_id, d2.dataset_id AS alias_id,
               lower(r.ref) IN {_in(rules.PLACEHOLDER_DATASETS)} AS placeholder
        FROM (SELECT DISTINCT model_id, val AS ref FROM mt WHERE prefix = 'dataset') r
        LEFT JOIN dd d1 ON d1.hub_id = r.ref
        LEFT JOIN ({alias_sql}) al ON al.alias = r.ref
        LEFT JOIN dd d2 ON d2.hub_id = al.canonical""")
    unresolved = "direct_id IS NULL AND alias_id IS NULL"
    t.note(
        "dataset",
        "references resolved directly",
        t.n("SELECT count(*) FROM ref_ds WHERE direct_id IS NOT NULL"),
    )
    t.note(
        "dataset",
        "references resolved through a renamed-dataset alias",
        t.n("SELECT count(*) FROM ref_ds WHERE direct_id IS NULL AND alias_id IS NOT NULL"),
    )
    t.note(
        "dataset",
        "placeholder references dropped (imagefolder, generator, ...)",
        t.n(f"SELECT count(*) FROM ref_ds WHERE {unresolved} AND placeholder"),
    )
    t.note(
        "dataset",
        "references left unresolved",
        t.n(f"SELECT count(*) FROM ref_ds WHERE {unresolved} AND NOT placeholder"),
    )
    t.write(
        "model_dataset",
        """SELECT DISTINCT model_id, coalesce(direct_id, alias_id) AS dataset_id
                                FROM ref_ds WHERE coalesce(direct_id, alias_id) IS NOT NULL""",
    )


def build_lineage(t: Transform) -> None:
    """Parents resolve by stable object id first (survives renames), then by hub id."""
    t.q("""CREATE OR REPLACE TABLE raw_edges AS
        SELECT x.model_id AS child_model_id, coalesce(p1.model_id, p2.model_id) AS parent_model_id
        FROM (SELECT model_id, unnest(struct_extract(baseModels, 'models')) AS pm
              FROM mm WHERE baseModels IS NOT NULL) x
        LEFT JOIN mm p1 ON p1.object_id = struct_extract(x.pm, '_id')
        LEFT JOIN mm p2 ON p2.hub_id = struct_extract(x.pm, 'id')""")
    t.note(
        "lineage",
        "edges whose parent is not in the snapshot dropped",
        t.n("SELECT count(*) FROM raw_edges WHERE parent_model_id IS NULL"),
    )
    t.note(
        "lineage",
        "self-loop edges dropped",
        t.n("SELECT count(*) FROM raw_edges WHERE child_model_id = parent_model_id"),
    )
    t.q("""CREATE OR REPLACE TABLE edges AS
        SELECT DISTINCT child_model_id, parent_model_id FROM raw_edges
        WHERE parent_model_id IS NOT NULL AND child_model_id <> parent_model_id""")
    t.note(
        "lineage",
        "edges in 2-cycles (A->B and B->A; kept, queries guard cycles)",
        t.n(
            "SELECT count(*) FROM edges a JOIN edges b ON a.child_model_id = b.parent_model_id "
            "AND a.parent_model_id = b.child_model_id"
        ),
    )
    t.write("model_lineage", "SELECT child_model_id, parent_model_id FROM edges")


def build_snapshots(t: Transform, weekly_dir: Path, collector_dir: Path) -> None:
    weekly = sorted(weekly_dir.glob("*.parquet"))
    daily = sorted(collector_dir.glob("*.parquet"))
    if not weekly and not daily:
        log.info("model_snapshot  skipped (no weekly or collector files yet)")
        return
    t.q(f"""CREATE OR REPLACE TABLE tracked AS SELECT model_id, object_id, hub_id FROM mm
            WHERE downloads_all_time >= {rules.SNAPSHOT_MIN_ALL_TIME_DOWNLOADS}""")
    parts = []
    if weekly:
        files = ", ".join(literal(p.as_posix()) for p in weekly)
        parts.append(f"""SELECT tr.model_id, CAST(w.snapshot_date AS DATE) AS snapshot_date,
                                w.downloads AS downloads_30d, w.likes, 1 AS priority
                         FROM read_parquet([{files}]) w JOIN tracked tr ON tr.object_id = w._id""")
    if daily:
        files = ", ".join(literal(p.as_posix()) for p in daily)
        parts.append(f"""SELECT tr.model_id, CAST(c.snapshot_date AS DATE) AS snapshot_date,
                                c.downloads_30d, c.likes, 2 AS priority
                         FROM read_parquet([{files}], union_by_name = true) c
                         JOIN tracked tr ON tr.hub_id = c.model_hub_id""")
    t.q(f"""CREATE OR REPLACE TABLE snap AS
        SELECT model_id, snapshot_date, arg_min(downloads_30d, priority) AS downloads_30d,
               arg_min(likes, priority) AS likes
        FROM ({" UNION ALL ".join(parts)})
        WHERE downloads_30d IS NOT NULL AND likes IS NOT NULL
        GROUP BY model_id, snapshot_date""")
    t.note(
        "snapshot",
        "models tracked (all-time downloads >= threshold)",
        t.n("SELECT count(*) FROM tracked"),
    )
    t.note(
        "snapshot", "distinct snapshot dates", t.n("SELECT count(DISTINCT snapshot_date) FROM snap")
    )
    t.write("model_snapshot", "SELECT model_id, snapshot_date, downloads_30d, likes FROM snap")


# ------------------------------------------------------------------------------ entry point


def run(
    con: duckdb.DuckDBPyConnection,
    out_dir: Path,
    enrichment_dir: Path,
    weekly_dir: Path,
    collector_dir: Path,
) -> Transform:
    t = Transform(con, out_dir)
    for step in (
        stage_models,
        stage_tags,
        stage_datasets,
        build_lookups,
        build_model,
        build_dataset,
        build_tags,
    ):
        step(t)
    build_papers(t, enrichment_dir)
    build_model_dataset(t, enrichment_dir)
    build_lineage(t)
    build_snapshots(t, weekly_dir, collector_dir)
    return t


def write_report(t: Transform, manifest: dict, path: Path) -> None:
    lines = [
        "# Transform report\n",
        f"Source `{manifest['repo']}` @ `{manifest['resolved_sha']}`, "
        f"generated {dt.datetime.now().isoformat(timespec='seconds')}.\n",
        "## Output tables\n",
        md_table(["table", "rows"], sorted(t.rows.items()), None),
        "## Cleaning decisions (rules in transform/rules.py)\n",
        md_table(["area", "what", "count"], t.notes, None),
    ]
    path.write_text("\n".join(lines), encoding="utf-8")


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument(
        "--memory-limit", default="4GB", help="DuckDB memory cap; spills to disk beyond it"
    )
    args = parser.parse_args(argv)

    settings = load_settings()
    manifest = hub.load_manifest(settings.hub_stats_dir)
    con = duck.connect(settings.interim_dir / "duckdb_tmp", args.memory_limit)
    duck.register_hub_views(con, manifest)

    t = run(
        con,
        settings.processed_dir,
        settings.enrichment_dir,
        settings.weekly_slim_dir,
        settings.collector_dir,
    )
    report = settings.processed_dir / "transform_report.md"
    write_report(t, manifest, report)
    log.info("Report written to %s", report)


if __name__ == "__main__":
    main()
