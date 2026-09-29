import datetime as dt
from types import SimpleNamespace

from modellineage.acquisition import enrich
from modellineage.acquisition.weekly_snapshots import select_weeks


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


def test_select_weeks_keeps_latest_and_steps_back():
    weeks = {d: [] for d in ["2026-09-02", "2026-09-09", "2026-09-16", "2026-09-23"]}
    assert select_weeks(weeks, every=2) == ["2026-09-09", "2026-09-23"]
    assert select_weeks(weeks, since="2026-09-10") == ["2026-09-16", "2026-09-23"]
    assert select_weeks(weeks, limit=1) == ["2026-09-23"]
