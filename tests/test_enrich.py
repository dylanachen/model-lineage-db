import datetime as dt
from types import SimpleNamespace

from modellineage.acquisition import enrich
from modellineage.common import duck
from modellineage.transform import build_tables


class FakeApi:
    def dataset_info(self, name):
        moved = {"glue": "nyu-mll/glue", "org/same": "org/same"}
        if name not in moved:
            raise LookupError("not found")
        return SimpleNamespace(id=moved[name])

    def paper_info(self, arxiv_id):
        if arxiv_id != "2401.00002":
            raise LookupError("not found")
        return SimpleNamespace(
            title="T", published_at=dt.datetime(2024, 1, 3), upvotes=2, github_repo=None
        )


def test_resolve_aliases_records_moves_and_failures():
    records = {
        r["alias"]: r for r in enrich.resolve_aliases(FakeApi(), ["glue", "org/same", "nope"])
    }
    assert records["glue"]["canonical"] == "nyu-mll/glue"
    assert records["org/same"]["canonical"] is None  # not a rename
    assert records["nope"]["canonical"] is None and records["nope"]["status"] == "LookupError"


def test_fetch_papers_skips_unknown():
    papers = enrich.fetch_papers(FakeApi(), ["2401.00002", "9999.99999"])
    assert papers == [
        {
            "arxiv_id": "2401.00002",
            "title": "T",
            "published_at": "2024-01-03",
            "upvotes": 2,
            "github_repo": None,
        }
    ]


def test_enrichment_selects_only_unresolved_references(snapshot):
    with duck.connect(snapshot["tmp"] / "spill") as conn:
        duck.register_hub_views(conn, snapshot["manifest"])
        transform = build_tables.Transform(conn, snapshot["tmp"] / "processed")
        build_tables.stage_models(transform)
        build_tables.stage_tags(transform)
        build_tables.stage_datasets(transform)
        assert enrich.unresolved_dataset_names(transform, 10) == ["glue", "unknown-ds"]
        assert enrich.missing_paper_ids(transform) == ["2401.00002"]
        conn.execute("DROP VIEW papers")
        assert enrich.missing_paper_ids(transform) == ["2401.00001", "2401.00002"]
