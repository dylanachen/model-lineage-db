import csv

import duckdb

from modellineage.common import duck
from modellineage.transform import build_tables as bt


def read(path):
    with path.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def run(snapshot):
    con = duck.connect(snapshot["tmp"] / "duck_tmp")
    duck.register_hub_views(con, snapshot["manifest"])
    out = snapshot["tmp"] / "processed"
    t = bt.run(
        con, out, snapshot["enrichment"], snapshot["tmp"] / "weekly", snapshot["tmp"] / "daily"
    )
    return t, out, {what: n for _, what, n in t.notes}


def test_models_deduplicated_and_cleaned(snapshot):
    t, out, notes = run(snapshot)
    models = {m["hub_id"]: m for m in read(out / "model.csv")}
    assert len(models) == 5  # 'user/q' appears twice in the source
    assert models["user/q"]["last_modified"] == "2024-06-01 00:00:00"  # latest row kept
    assert models["org/base"]["model_id"] == "1"  # ids follow created_at order
    assert models["user/ft"]["param_count"] == "NULL"  # 3.9e16 is implausible
    assert models["org/base"]["param_count"] == "7000000000"
    assert (
        models["user/ft"]["derivation"] == "adapter" and models["org/base"]["derivation"] == "NULL"
    )
    assert notes["duplicate ids removed (kept latest lastModified)"] == 1


def test_first_license_tag_wins(snapshot):
    _, out, notes = run(snapshot)
    licenses = {r["license_id"]: r["name"] for r in read(out / "license.csv")}
    models = {m["hub_id"]: m for m in read(out / "model.csv")}
    assert licenses[models["user/ft"]["license_id"]] == "mit"
    assert notes["models with several license tags (first one kept)"] == 1


def test_tags_keep_case_variants_and_drop_long(snapshot):
    _, out, notes = run(snapshot)
    tags = {r["name"]: r["tag_type"] for r in read(out / "tag.csv")}
    assert "LoRA" in tags and "lora" in tags  # distinct rows; binary collation in MySQL
    assert (
        tags["en"] == "language" and tags["gguf"] == "format" and tags["transformers"] == "library"
    )
    assert not any(":" in name for name in tags)
    assert notes["distinct free-form tags longer than the column limit dropped"] == 1


def test_papers_template_removed_and_versions_normalized(snapshot):
    _, out, notes = run(snapshot)
    links = read(out / "model_paper.csv")
    assert sorted(r["arxiv_id"] for r in links) == ["2401.00001", "2401.00002"]
    assert notes["template citation rows removed (1910.09700)"] == 1
    assert notes["referenced papers filled from API enrichment"] == 1
    papers = {r["arxiv_id"]: r for r in read(out / "paper.csv")}
    assert papers["2401.00002"]["title"] == "Enriched"
    assert papers["2401.00001"]["github_repo"] == "https://github.com/x/y"


def test_dataset_references_resolve_via_alias(snapshot):
    _, out, notes = run(snapshot)
    assert len(read(out / "model_dataset.csv")) == 2  # org/d1 directly, glue via alias
    assert notes["references resolved through a renamed-dataset alias"] == 1
    assert notes["placeholder references dropped (imagefolder, generator, ...)"] == 1
    assert notes["references left unresolved"] == 1


def test_lineage_drops_self_loops_and_unknown_parents(snapshot):
    _, out, notes = run(snapshot)
    edges = {(r["child_model_id"], r["parent_model_id"]) for r in read(out / "model_lineage.csv")}
    assert all(c != p for c, p in edges)
    assert notes["self-loop edges dropped"] == 1
    assert notes["edges whose parent is not in the snapshot dropped"] == 1
    assert notes["edges in 2-cycles (A->B and B->A; kept, queries guard cycles)"] == 2


def test_snapshots_skipped_without_history(snapshot):
    t, out, _ = run(snapshot)
    assert "model_snapshot" not in t.rows and not (out / "model_snapshot.csv").exists()


def test_snapshots_prefer_weekly_and_filter_missing_metrics(snapshot):
    weekly = snapshot["tmp"] / "weekly"
    daily = snapshot["tmp"] / "daily"
    weekly.mkdir()
    daily.mkdir()
    con = duckdb.connect()
    con.execute(f"""COPY (SELECT * FROM (VALUES
        ('o2', DATE '2026-09-23', 20, 2),
        ('o1', DATE '2026-09-23', 99, 9)
    ) t(_id, snapshot_date, downloads, likes))
    TO '{weekly / "week.parquet"}' (FORMAT parquet)""")
    con.execute(f"""COPY (SELECT * FROM (VALUES
        ('user/ft', DATE '2026-09-23', 30, 3),
        ('user/ft', DATE '2026-09-24', 40, 4),
        ('user/ft', DATE '2026-09-25', NULL, 5),
        ('unknown/model', DATE '2026-09-24', 50, 5)
    ) t(model_hub_id, snapshot_date, downloads_30d, likes))
    TO '{daily / "daily.parquet"}' (FORMAT parquet)""")
    con.close()

    _, out, _ = run(snapshot)
    rows = sorted(read(out / "model_snapshot.csv"), key=lambda row: row["snapshot_date"])
    assert [(row["snapshot_date"], row["downloads_30d"], row["likes"]) for row in rows] == [
        ("2026-09-23", "20", "2"),
        ("2026-09-24", "40", "4"),
    ]
