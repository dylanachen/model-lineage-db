"""Profile the raw snapshot before schema design.

Reports types, sizes, skew, reference resolution, and lineage issues; --skip-weekly avoids HTTP.
"""

from __future__ import annotations

import argparse
import datetime as dt
import sys
import time
from collections.abc import Callable
from pathlib import Path

import duckdb

from modellineage.common import duck, hub
from modellineage.common.config import load_settings
from modellineage.common.duck import ident, pick
from modellineage.common.markdown import fmt, table
from modellineage.transform.rules import DERIVATIONS

DOWNLOAD_THRESHOLDS = (100, 1_000, 10_000, 100_000)


class Report:
    """Collects Markdown and echoes it to the console as it is produced."""

    def __init__(self) -> None:
        self.lines: list[str] = []

    def emit(self, text: str = "") -> None:
        print(text, flush=True)
        self.lines.append(text)

    def heading(self, text: str, level: int = 2) -> None:
        self.emit(f"\n{'#' * level} {text}\n")

    def paragraph(self, text: str) -> None:
        self.emit(text + "\n")

    def table(self, columns, rows, limit: int | None = 25) -> None:
        self.emit(table(columns, rows, limit))

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("\n".join(self.lines), encoding="utf-8")


class Profile:
    """Profiling context: DuckDB connection, report, discovered schemas, and key numbers."""

    def __init__(self, con: duckdb.DuckDBPyConnection, rep: Report) -> None:
        self.con, self.report = con, rep
        self.schemas: dict[str, dict[str, str]] = {}
        self.stats: dict[str, int] = {}

    def run(self, sql: str):
        cur = self.con.execute(sql)
        return [d[0] for d in cur.description], cur.fetchall()

    def scalar(self, sql: str):
        return self.con.execute(sql).fetchone()[0]

    def show(self, sql: str, limit: int | None = 25) -> None:
        self.report.table(*self.run(sql), limit=limit)

    @property
    def models(self) -> dict[str, str]:
        return self.schemas["models"]

    @property
    def model_id(self) -> str:
        return ident(pick(self.models, "id", "modelId"))


def select_without(columns, view: str, patterns: tuple[str, ...], limit: int = 3) -> str:
    """SELECT all columns except long-text ones whose names contain any pattern."""
    keep = [ident(c) for c in columns if not any(k in c.lower() for k in patterns)]
    return f"SELECT {', '.join(keep)} FROM {view} LIMIT {limit}"


def section(ctx: Profile, title: str, fn: Callable[[Profile], None]) -> None:
    """Run one report section; an unexpected schema records an error instead of aborting."""
    ctx.report.heading(title)
    started = time.time()
    try:
        fn(ctx)
    except Exception as exc:  # noqa: BLE001 - keep profiling the remaining sections
        ctx.report.paragraph(f"**ERROR in this section:** `{type(exc).__name__}: {exc}`")
    print(f"   [{title}: {time.time() - started:.1f}s]", flush=True)


def schema_counts(ctx: Profile) -> None:
    for view, columns in ctx.schemas.items():
        n = ctx.scalar(f"SELECT count(*) FROM {view}")
        ctx.stats[f"{view}_rows"] = n
        ctx.report.paragraph(f"**{view}** - {n:,} rows, {len(columns)} columns")
        ctx.report.table(["column", "type"], list(columns.items()), limit=None)


def model_metrics(ctx: Profile) -> None:
    mc = ctx.models
    auth = pick(mc, "author")
    created, modified = (
        pick(mc, "createdAt", "created_at"),
        pick(mc, "lastModified", "last_modified"),
    )
    downloads, downloads_all, likes = (
        pick(mc, "downloads"),
        pick(mc, "downloadsAllTime"),
        pick(mc, "likes"),
    )
    gated = pick(mc, "gated")

    exprs = [
        "count(*) AS rows",
        f"count(DISTINCT {ctx.model_id}) AS distinct_ids",
        f"max(length({ctx.model_id})) AS max_id_len",
    ]
    if auth:
        a = ident(auth)
        exprs += [
            f"count(DISTINCT {a}) AS distinct_authors",
            f"max(length({a})) AS max_author_len",
            f"count(*) FILTER (WHERE {a} IS NULL) AS null_author",
        ]
    ctx.show(f"SELECT {', '.join(exprs)} FROM models")

    if created:
        c = ident(created)
        extra = (
            f", count(*) FILTER (WHERE {ident(modified)} < {c}) AS modified_before_created"
            if modified
            else ""
        )
        ctx.show(
            f"SELECT min({c}) AS first_created, max({c}) AS last_created, "
            f"count(*) FILTER (WHERE {c} IS NULL) AS null_created{extra} FROM models"
        )

    ctx.report.paragraph(
        "Null share (%) of scalar model columns (drives NULL vs NOT NULL in the DDL):"
    )
    scalar_cols = [
        c
        for c, t in mc.items()
        if not t.upper().startswith(("STRUCT", "MAP")) and not t.endswith("]")
    ]
    parts = [
        f"round(100.0 * count(*) FILTER (WHERE {ident(c)} IS NULL) / count(*), 2) AS {ident(c)}"
        for c in scalar_cols
    ]
    ctx.show(f"SELECT {', '.join(parts)} FROM models")

    for column, label in (
        (downloads, "downloads (30d)"),
        (downloads_all, "downloadsAllTime"),
        (likes, "likes"),
    ):
        if not column:
            continue
        c = ident(column)
        ctx.report.paragraph(
            f"Distribution of **{label}** (skew matters for selectivity experiments):"
        )
        buckets = ", ".join(
            f"count(*) FILTER (WHERE {c} >= {t}) AS ge_{t}" for t in DOWNLOAD_THRESHOLDS
        )
        ctx.show(f"""SELECT count(*) FILTER (WHERE {c} = 0) AS zero,
                     approx_quantile({c}, 0.5) AS p50, approx_quantile({c}, 0.9) AS p90,
                     approx_quantile({c}, 0.99) AS p99, approx_quantile({c}, 0.999) AS p999,
                     max({c}) AS max, {buckets} FROM models""")
    if downloads_all:
        for t in DOWNLOAD_THRESHOLDS:
            ctx.stats[f"models_alltime_ge_{t}"] = ctx.scalar(
                f"SELECT count(*) FROM models WHERE {ident(downloads_all)} >= {t}"
            )
    if gated:
        ctx.report.paragraph("`gated` values (checks the ENUM in the DDL):")
        ctx.show(
            f"SELECT CAST({ident(gated)} AS VARCHAR) AS gated, count(*) AS n FROM models "
            f"GROUP BY 1 ORDER BY n DESC"
        )


def task_distributions(ctx: Profile) -> None:
    for column, label in (
        (pick(ctx.models, "pipeline_tag", "pipelineTag"), "pipeline_tag (task)"),
        (pick(ctx.models, "library_name", "libraryName"), "library_name"),
    ):
        if not column:
            ctx.report.paragraph(f"Column for {label} not found.")
            continue
        c = ident(column)
        distinct = ctx.scalar(f"SELECT count(DISTINCT {c}) FROM models")
        ctx.report.paragraph(
            f"**{label}** - {distinct:,} distinct non-null values. Most common (incl. NULL):"
        )
        ctx.show(f"""SELECT {c} AS value, count(*) AS models,
                     round(100.0 * count(*) / sum(count(*)) OVER (), 2) AS pct
                     FROM models GROUP BY 1 ORDER BY models DESC""")
        ctx.report.paragraph(f"Rarest {label} values (candidates for the selective side of E1):")
        ctx.show(
            f"SELECT {c} AS value, count(*) AS models FROM models WHERE {c} IS NOT NULL "
            f"GROUP BY 1 ORDER BY models ASC, value LIMIT 10"
        )


def build_tag_table(ctx: Profile) -> None:
    tags = pick(ctx.models, "tags")
    tag_list = duck.string_list_expr(tags, ctx.models[tags])
    ctx.con.execute(f"""
        CREATE OR REPLACE TABLE mtags AS
        SELECT model, tag,
               CASE WHEN contains(tag, ':') THEN split_part(tag, ':', 1) ELSE '' END AS prefix,
               CASE WHEN contains(tag, ':') THEN substr(tag, length(split_part(tag, ':', 1)) + 2)
                    ELSE tag END AS val
        FROM (SELECT {ctx.model_id} AS model, unnest({tag_list}) AS tag FROM models)""")


def tag_metrics(ctx: Profile) -> None:
    build_tag_table(ctx)
    ctx.show("""SELECT count(*) AS tag_rows, count(DISTINCT tag) AS distinct_tags,
                round(count(*) / count(DISTINCT model), 2) AS avg_tags_per_tagged_model,
                max(length(tag)) AS max_tag_len FROM mtags""")
    ctx.report.paragraph(
        "Tag prefixes (prefix '' = free-form tag). Decides which tags become relations:"
    )
    ctx.show(
        """SELECT prefix, count(*) AS tag_rows, count(DISTINCT val) AS distinct_values,
                count(DISTINCT model) AS models_with_prefix FROM mtags
                GROUP BY 1 ORDER BY tag_rows DESC""",
        limit=40,
    )
    ctx.report.paragraph("Most common free-form tags (look for format/library noise to drop):")
    ctx.show(
        "SELECT tag, count(*) AS models FROM mtags WHERE prefix = '' "
        "GROUP BY 1 ORDER BY models DESC",
        limit=30,
    )
    ctx.stats["free_tag_rows"] = ctx.scalar("SELECT count(*) FROM mtags WHERE prefix = ''")
    ctx.stats["free_tag_distinct"] = ctx.scalar(
        "SELECT count(DISTINCT tag) FROM mtags WHERE prefix = ''"
    )
    ctx.report.paragraph("Licenses (from `license:` tags):")
    ctx.show(
        "SELECT val AS license, count(*) AS models FROM mtags WHERE prefix = 'license' "
        "GROUP BY 1 ORDER BY models DESC",
        limit=20,
    )
    ctx.stats["license_distinct"] = ctx.scalar(
        "SELECT count(DISTINCT val) FROM mtags WHERE prefix = 'license'"
    )
    ctx.report.paragraph(
        "`base_model:` tags split by relation word (cross-check for the baseModels field):"
    )
    ctx.show("""SELECT CASE WHEN contains(val, ':') THEN split_part(val, ':', 1)
                            ELSE '(plain)' END AS relation,
                       count(*) AS tag_rows
                FROM mtags WHERE prefix = 'base_model' GROUP BY 1 ORDER BY 2 DESC""")


def reference_checks(ctx: Profile) -> None:
    datasets, papers = ctx.schemas.get("datasets", {}), ctx.schemas.get("papers", {})

    ctx.report.paragraph("**`dataset:` references -> model_dataset**")
    ctx.show(
        "SELECT count(*) AS ref_rows, count(DISTINCT val) AS distinct_datasets, "
        "count(DISTINCT model) AS models_with_refs FROM mtags WHERE prefix = 'dataset'"
    )
    dataset_id = pick(datasets, "id") if datasets else None
    if dataset_id:
        ctx.con.execute(
            f"CREATE OR REPLACE TABLE ds_ids AS "
            f"SELECT DISTINCT {ident(dataset_id)} AS id FROM datasets"
        )
        ctx.show("""SELECT count(*) AS ref_rows,
                           count(*) FILTER (WHERE d.id IS NOT NULL) AS resolved,
                           round(100.0 * count(*) FILTER (WHERE d.id IS NOT NULL) / count(*), 2)
                             AS pct_resolved
                    FROM mtags t LEFT JOIN ds_ids d ON d.id = t.val WHERE t.prefix = 'dataset'""")
        ctx.stats["model_dataset_rows"] = ctx.scalar(
            "SELECT count(*) FROM mtags t JOIN ds_ids d ON d.id = t.val WHERE t.prefix = 'dataset'"
        )
        ctx.report.paragraph(
            "Most common unresolved dataset references (missing org prefix? deleted?):"
        )
        ctx.show(
            """SELECT t.val, count(*) AS models FROM mtags t LEFT JOIN ds_ids d ON d.id = t.val
                    WHERE t.prefix = 'dataset' AND d.id IS NULL GROUP BY 1 ORDER BY 2 DESC""",
            limit=15,
        )
    ctx.report.paragraph("Most-referenced datasets:")
    ctx.show(
        "SELECT val AS dataset, count(*) AS models FROM mtags WHERE prefix = 'dataset' "
        "GROUP BY 1 ORDER BY 2 DESC",
        limit=15,
    )

    ctx.report.paragraph(
        "**`arxiv:` references -> model_paper** (look for template IDs dominating the top)"
    )
    ctx.show(
        "SELECT count(*) AS ref_rows, count(DISTINCT val) AS distinct_papers, "
        "count(DISTINCT model) AS models_with_refs FROM mtags WHERE prefix = 'arxiv'"
    )
    ctx.show(
        "SELECT val AS arxiv_id, count(*) AS models FROM mtags WHERE prefix = 'arxiv' "
        "GROUP BY 1 ORDER BY 2 DESC",
        limit=15,
    )
    ctx.stats["model_paper_rows_raw"] = ctx.scalar(
        "SELECT count(*) FROM mtags WHERE prefix = 'arxiv'"
    )
    paper_id = pick(papers, "arxiv_id", "id", "paper_id") if papers else None
    if paper_id:
        ctx.con.execute(
            f"CREATE OR REPLACE TABLE p_ids AS "
            f"SELECT DISTINCT CAST({ident(paper_id)} AS VARCHAR) AS id FROM papers"
        )
        ctx.show("""SELECT count(DISTINCT t.val) AS distinct_refs,
                    count(DISTINCT t.val) FILTER (WHERE p.id IS NOT NULL) AS in_arxiv_papers_split,
                    count(DISTINCT t.val) FILTER (WHERE p.id IS NULL) AS need_api_enrichment
                    FROM mtags t LEFT JOIN p_ids p ON p.id = t.val WHERE t.prefix = 'arxiv'""")
        ctx.stats["arxiv_needing_api"] = ctx.scalar(
            "SELECT count(DISTINCT t.val) FROM mtags t LEFT JOIN p_ids p ON p.id = t.val "
            "WHERE t.prefix = 'arxiv' AND p.id IS NULL"
        )


def lineage_metrics(ctx: Profile) -> None:
    base = pick(ctx.models, "baseModels")
    if not base:
        ctx.report.paragraph(
            "No `baseModels` column - lineage must come from `base_model:` tags instead."
        )
        return
    ctx.report.paragraph(f"`baseModels` type: `{ctx.models[base]}`. Three raw examples:")
    ctx.show(
        f"SELECT {ctx.model_id} AS model, CAST({ident(base)} AS VARCHAR) AS raw FROM models "
        f"WHERE {ident(base)} IS NOT NULL LIMIT 3"
    )
    edges_sql = duck.base_model_edges_sql(pick(ctx.models, "id", "modelId"), base, ctx.models[base])
    ctx.con.execute(f"CREATE OR REPLACE TABLE edges AS {edges_sql}")
    ctx.con.execute(
        f"CREATE OR REPLACE TABLE m_ids AS SELECT DISTINCT {ctx.model_id} AS id FROM models"
    )

    ctx.show("""SELECT count(DISTINCT child) AS models_with_base, count(*) AS edges,
                count(*) FILTER (WHERE m.id IS NOT NULL) AS edges_parent_resolves,
                count(*) FILTER (WHERE child = parent) AS self_loops,
                count(*) - count(DISTINCT (child, parent)) AS duplicate_edges
                FROM edges e LEFT JOIN m_ids m ON m.id = e.parent""")
    ctx.stats["lineage_edges_resolved"] = ctx.scalar(
        "SELECT count(DISTINCT (child, parent)) FROM edges e JOIN m_ids m ON m.id = e.parent "
        "WHERE child <> parent"
    )
    ctx.report.paragraph(f"Relation values (schema ENUM currently assumes {sorted(DERIVATIONS)}):")
    ctx.show("SELECT relation, count(*) AS edges FROM edges GROUP BY 1 ORDER BY 2 DESC")
    ctx.report.paragraph("Parents per child (multi-parent = merges; confirms M:N):")
    ctx.show(
        """SELECT parents, count(*) AS children FROM
                (SELECT child, count(*) AS parents FROM edges GROUP BY child)
                GROUP BY 1 ORDER BY 1""",
        limit=10,
    )
    ctx.report.paragraph("Largest families (direct children by relation) - candidates for Q2/E3:")
    by_relation = ", ".join(
        f"count(*) FILTER (WHERE relation = '{r}') AS {r}" for r in sorted(DERIVATIONS)
    )
    ctx.show(
        f"SELECT parent, count(*) AS children, {by_relation} FROM edges "
        f"GROUP BY parent ORDER BY children DESC",
        limit=20,
    )

    iterations, converged = _lineage_depth(ctx.con)
    note = (
        "converged" if converged else "hit the iteration cap - the lineage graph likely has cycles"
    )
    ctx.report.paragraph(
        f"Chain depth (generations below a root), {note} after {iterations} iterations:"
    )
    ctx.show("SELECT d AS depth, count(*) AS models FROM depth GROUP BY 1 ORDER BY 1", limit=45)


def _lineage_depth(con: duckdb.DuckDBPyConnection, max_iterations: int = 40) -> tuple[int, bool]:
    """Longest-path depth per node by iterative relaxation (terminates even with cycles)."""
    con.execute("""CREATE OR REPLACE TABLE depth AS
                   SELECT node, 0 AS d
                   FROM (SELECT child AS node FROM edges UNION SELECT parent FROM edges)""")
    for iteration in range(1, max_iterations + 1):
        con.execute("""CREATE OR REPLACE TABLE depth_new AS
            SELECT n.node, greatest(n.d, coalesce(max(p.d) + 1, 0)) AS d
            FROM depth n LEFT JOIN edges e ON e.child = n.node AND e.child <> e.parent
            LEFT JOIN depth p ON p.node = e.parent GROUP BY n.node, n.d""")
        changed = con.execute(
            "SELECT count(*) FROM depth_new n JOIN depth o USING (node) WHERE n.d <> o.d"
        ).fetchone()[0]
        con.execute("CREATE OR REPLACE TABLE depth AS SELECT * FROM depth_new")
        if changed == 0:
            return iteration, True
    return max_iterations, False


def dataset_authors(ctx: Profile) -> None:
    datasets = ctx.schemas.get("datasets")
    model_author = ident(pick(ctx.models, "author"))
    if datasets:
        d_id, d_author, d_dl = (
            pick(datasets, "id"),
            pick(datasets, "author"),
            pick(datasets, "downloads"),
        )
        extra = (
            f", approx_quantile({ident(d_dl)}, 0.5) AS p50_downloads, "
            f"max({ident(d_dl)}) AS max_downloads"
            if d_dl
            else ""
        )
        ctx.show(
            f"SELECT count(*) AS datasets, max(length({ident(d_id)})) AS max_id_len, "
            f"count(DISTINCT {ident(d_author)}) AS distinct_authors{extra} FROM datasets"
        )
        ctx.stats["author_rows"] = ctx.scalar(
            f"SELECT count(*) FROM (SELECT {model_author} FROM models "
            f"UNION SELECT {ident(d_author)} FROM datasets)"
        )
        ctx.report.paragraph(
            "Distinct authors across models + datasets (author table size): "
            f"{ctx.stats['author_rows']:,}"
        )
    ctx.report.paragraph("Top authors by model count (skew for author-level GROUP BY / E5):")
    ctx.show(
        f"SELECT {model_author} AS author, count(*) AS models FROM models "
        "GROUP BY 1 ORDER BY 2 DESC",
        limit=15,
    )
    hints = [
        f"{view}.{c}"
        for view, columns in ctx.schemas.items()
        for c in columns
        if any(k in c.lower() for k in ("org", "type", "isuser", "kind"))
    ]
    ctx.report.paragraph(
        "Columns that might distinguish users from orgs: " + (", ".join(hints) or "none found")
    )


def paper_metrics(ctx: Profile) -> None:
    papers = ctx.schemas.get("papers")
    if not papers:
        ctx.report.paragraph("arxiv_papers subset not found in this revision.")
        return
    ctx.show(select_without(papers, "papers", ("summary", "abstract")))
    published, github = (
        pick(papers, "publishedAt", "published_at"),
        pick(papers, "githubRepo", "github_repo"),
    )
    parts = ["count(*) AS papers"]
    if published:
        parts += [
            f"min({ident(published)}) AS first_published",
            f"max({ident(published)}) AS last_published",
        ]
    if github:
        parts.append(f"count({ident(github)}) AS with_github_repo")
    ctx.show(f"SELECT {', '.join(parts)} FROM papers")


def parameter_counts(ctx: Profile) -> None:
    column = pick(ctx.models, "safetensors")
    if not column:
        ctx.report.paragraph("No safetensors column.")
        return
    column_type = ctx.models[column].upper()
    expr = (
        f"struct_extract({ident(column)}, 'total')"
        if column_type.startswith("STRUCT")
        else f"TRY_CAST(json_extract_string(CAST({ident(column)} AS JSON), '$.total') AS BIGINT)"
    )
    ctx.report.paragraph(f"`safetensors` type: `{ctx.models[column]}` -> param_count via `{expr}`")
    ctx.show(
        f"SELECT count({expr}) AS models_with_param_count, approx_quantile({expr}, 0.5) AS p50, "
        f"approx_quantile({expr}, 0.99) AS p99, max({expr}) AS max FROM models"
    )


def inspect_weekly(ctx: Profile, dest: Path, max_sample_mb: float) -> None:
    from huggingface_hub import HfApi, hf_hub_download

    api = HfApi()
    sha = api.dataset_info(hub.WEEKLY).sha
    entries = [
        e
        for e in api.list_repo_tree(hub.WEEKLY, repo_type="dataset", recursive=True, revision=sha)
        if e.path.endswith(".parquet") and getattr(e, "size", None) is not None
    ]
    ctx.report.paragraph(
        f"Repo `{hub.WEEKLY}` @ `{sha}` - {len(entries):,} parquet files. "
        "Assumed layout `<repo_type>/<snapshot>/...parquet` (verify below)."
    )

    groups: dict[str, dict[str, list]] = {}
    for entry in entries:
        parts = entry.path.split("/")
        repo_type = parts[0] if len(parts) > 1 else "(root)"
        snapshot = parts[1] if len(parts) > 2 else Path(entry.path).stem
        groups.setdefault(repo_type, {}).setdefault(snapshot, []).append(entry)

    rows = []
    for repo_type, snapshots in sorted(groups.items()):
        keys = sorted(snapshots)
        size_gb = sum(f.size for files in snapshots.values() for f in files) / 1e9
        rows.append((repo_type, len(keys), keys[0], keys[-1], round(size_gb, 2)))
    ctx.report.table(["repo_type dir", "snapshots", "first", "last", "total GB"], rows)
    ctx.report.paragraph("Sample paths: " + ", ".join(f"`{e.path}`" for e in entries[:5]))

    models_dir = next((k for k in groups if "model" in k.lower()), None)
    if not models_dir:
        ctx.report.paragraph("No models directory found - inspect the listing above manually.")
        return
    ctx.stats["weekly_model_snapshots"] = len(groups[models_dir])
    latest = sorted(groups[models_dir])[-1]
    sample = sorted(groups[models_dir][latest], key=lambda e: e.path)[0]
    size_mb = sample.size / 1e6
    if size_mb > max_sample_mb:
        ctx.report.paragraph(
            f"Latest models snapshot file `{sample.path}` is {size_mb:,.0f} MB "
            "(over the limit); not downloaded."
        )
        return
    path = hf_hub_download(
        hub.WEEKLY, sample.path, repo_type="dataset", revision=sha, local_dir=str(dest)
    )
    ctx.con.execute(
        f"CREATE OR REPLACE VIEW weekly_sample AS SELECT * FROM read_parquet({duck.literal(path)})"
    )
    ctx.report.paragraph(f"Inspected `{sample.path}` ({size_mb:,.0f} MB):")
    ctx.show("DESCRIBE weekly_sample", limit=None)
    ctx.report.paragraph(f"Rows in this file: {ctx.scalar('SELECT count(*) FROM weekly_sample'):,}")
    columns = [r[0] for r in ctx.con.execute("DESCRIBE weekly_sample").fetchall()]
    ctx.show(select_without(columns, "weekly_sample", ("card", "description", "readme")))


def table_estimates(ctx: Profile) -> None:
    s = ctx.stats
    rows = [
        ("author", s.get("author_rows"), "distinct authors in models + datasets"),
        ("model", s.get("models_rows"), ""),
        ("dataset", s.get("datasets_rows"), ""),
        (
            "paper",
            s.get("papers_rows"),
            f"+ {fmt(s.get('arxiv_needing_api'))} referenced IDs need API enrichment",
        ),
        ("license", s.get("license_distinct"), "distinct license: values"),
        ("tag", s.get("free_tag_distinct"), "distinct free-form tags (before noise filtering)"),
        ("model_tag", s.get("free_tag_rows"), "free-form tag rows (before noise filtering)"),
        ("model_dataset", s.get("model_dataset_rows"), "resolved dataset: refs"),
        ("model_paper", s.get("model_paper_rows_raw"), "arxiv: refs, before template filtering"),
        (
            "model_lineage",
            s.get("lineage_edges_resolved"),
            "distinct resolved edges, no self-loops",
        ),
    ]
    ctx.report.table(["table", "est. rows", "note"], rows, limit=None)
    weeks = s.get("weekly_model_snapshots")
    if weeks:
        ctx.report.paragraph(
            f"**model_snapshot sizing** - {weeks} weekly model snapshots available:"
        )
        ctx.report.table(
            ["threshold (downloadsAllTime >=)", "models", f"x {weeks} weeks (upper bound)"],
            [
                (t, s.get(f"models_alltime_ge_{t}"), (s.get(f"models_alltime_ge_{t}") or 0) * weeks)
                for t in DOWNLOAD_THRESHOLDS
            ],
            limit=None,
        )


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument(
        "--skip-weekly", action="store_true", help="skip the weekly-snapshots inspection"
    )
    parser.add_argument("--weekly-sample-max-mb", type=float, default=1500)
    parser.add_argument(
        "--memory-limit", default="4GB", help="DuckDB memory cap; spills to disk beyond it"
    )
    parser.add_argument(
        "--redownload", action="store_true", help="download even if a manifest exists"
    )
    args = parser.parse_args(argv)

    settings = load_settings()
    if args.redownload or not (settings.hub_stats_dir / hub.MANIFEST_NAME).is_file():
        manifest = hub.download_hub_stats(settings.hub_stats_dir, settings.hub_stats_revision)
    else:
        manifest = hub.load_manifest(settings.hub_stats_dir)

    con = duck.connect(settings.interim_dir / "duckdb_tmp", args.memory_limit)
    rep = Report()
    ctx = Profile(con, rep)
    ctx.schemas = duck.register_hub_views(con, manifest)
    if "models" not in ctx.schemas:
        sys.exit("models subset not found - check the manifest / repository layout.")

    rep.emit("# hub-stats profiling report")
    rep.paragraph(
        f"Generated {dt.datetime.now().isoformat(timespec='seconds')} "
        f"with DuckDB {duckdb.__version__}. "
        f"Source `{manifest['repo']}` @ `{manifest['resolved_sha']}` "
        f"(downloaded {manifest['downloaded_at_utc']})."
    )

    sections: list[tuple[str, Callable[[Profile], None]]] = [
        ("1. Schemas and row counts", schema_counts),
        ("2. Models: keys, dates, nulls, popularity skew", model_metrics),
        ("3. Task and library distributions", task_distributions),
        ("4. Tags and typed prefixes", tag_metrics),
        ("5. Dataset and paper references", reference_checks),
        ("6. Lineage (baseModels)", lineage_metrics),
        ("7. Datasets and authors", dataset_authors),
        ("8. arXiv papers subset", paper_metrics),
        ("9. Parameter counts", parameter_counts),
    ]
    if not args.skip_weekly:
        sections.append(
            (
                "10. Weekly snapshots",
                lambda c: inspect_weekly(c, settings.weekly_dir, args.weekly_sample_max_mb),
            )
        )
    sections.append(("11. Estimated MySQL table sizes", table_estimates))

    for title, fn in sections:
        section(ctx, title, fn)

    out = settings.profiling_dir / "profile_report.md"
    rep.save(out)
    print(f"\nReport written to {out}")


if __name__ == "__main__":
    main()
