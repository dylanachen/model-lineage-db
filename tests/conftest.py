"""Synthetic hub-stats snapshot with the real column types and the quirks found in profiling."""

import json
import os
from pathlib import Path

import duckdb
import pytest

from modellineage.common.config import load_settings
from modellineage.common.db import connect


@pytest.fixture
def mysql_conn():
    """Open local MySQL only when the database tests are requested."""
    if os.getenv("MODELLINEAGE_TEST_MYSQL") != "1":
        pytest.skip("set MODELLINEAGE_TEST_MYSQL=1 to run against local MySQL")
    with connect(load_settings().mysql, local_infile=True) as conn:
        yield conn


MODELS_SQL = """
SELECT * FROM (VALUES
  ('o1', 'org/base',   'org',   'text-generation', 'transformers', TIMESTAMP '2022-03-02 00:00:00', TIMESTAMP '2024-01-01',
   100, 5000, 9, {'total': 7000000000}, ['transformers', 'LoRA', 'lora', 'en', 'license:apache-2.0', 'arxiv:1910.09700', 'arxiv:2401.00001v2', 'arxiv:2401.00002', 'dataset:glue', 'region:us'],
   NULL),
  ('o2', 'user/ft',    'user',  'text-generation', 'peft', TIMESTAMP '2024-02-01', TIMESTAMP '2024-02-02',
   50, 20000, 1, {'total': 39200000000000000}, ['peft', 'license:mit', 'license:apache-2.0', 'dataset:org/d1', 'dataset:imagefolder', 'dataset:unknown-ds'],
   {'relation': 'adapter', 'models': [{'_id': 'o1', 'id': 'org/base'}]}),
  ('o3', 'user/q',     'user',  NULL, NULL, TIMESTAMP '2024-03-01', TIMESTAMP '2024-01-01',
   0, 0, 0, NULL, ['gguf', repeat('x', 300)],
   {'relation': 'quantized', 'models': [{'_id': 'o2', 'id': 'user/ft'}, {'_id': 'zz', 'id': 'gone/model'}]}),
  ('o4', 'user/loop',  'user',  NULL, NULL, TIMESTAMP '2024-04-01', TIMESTAMP '2024-04-02',
   0, 0, 0, NULL, [],
   {'relation': 'finetune', 'models': [{'_id': 'o4', 'id': 'user/loop'}, {'_id': 'o5', 'id': 'user/cyc'}]}),
  ('o5', 'user/cyc',   'user',  NULL, NULL, TIMESTAMP '2024-05-01', TIMESTAMP '2024-05-02',
   0, 0, 0, NULL, [],
   {'relation': 'merge', 'models': [{'_id': 'o4', 'id': 'user/loop'}, {'_id': 'o1', 'id': 'org/base'}]}),
  ('o6', 'user/q',     'user',  NULL, NULL, TIMESTAMP '2024-03-01', TIMESTAMP '2024-06-01',
   0, 0, 0, NULL, ['gguf', repeat('x', 300)],
   {'relation': 'quantized', 'models': [{'_id': 'o2', 'id': 'user/ft'}, {'_id': 'zz', 'id': 'gone/model'}]})
) t(_id, id, author, pipeline_tag, library_name, createdAt, lastModified, downloads, downloadsAllTime,
    likes, safetensors, tags, baseModels)
"""


@pytest.fixture
def snapshot(tmp_path: Path) -> dict:
    """Writes models/datasets/papers Parquet plus enrichment files; returns paths."""
    con = duckdb.connect()
    raw = tmp_path / "raw"
    raw.mkdir()
    con.execute(f"COPY ({MODELS_SQL}) TO '{raw / 'models.parquet'}' (FORMAT parquet)")
    con.execute(f"""COPY (SELECT * FROM (VALUES
        ('d0', 'nyu-mll/glue', 'nyu-mll', TIMESTAMP '2023-01-01', TIMESTAMP '2023-01-01', 5, 50, 1),
        ('d1', 'org/d1', 'org', TIMESTAMP '2023-02-01', TIMESTAMP '2023-02-01', 1, 10, 0)
      ) t(_id, id, author, createdAt, lastModified, downloads, downloadsAllTime, likes))
      TO '{raw / "datasets.parquet"}' (FORMAT parquet)""")
    con.execute(f"""COPY (SELECT * FROM (VALUES
        ('2401.00001', 'A paper', TIMESTAMP '2024-01-02 10:00:00', 3, 'https://github.com/x/y')
      ) t(id, title, publishedAt, upvotes, githubRepo))
      TO '{raw / "arxiv_papers.parquet"}' (FORMAT parquet)""")
    enrichment = tmp_path / "enrichment"
    enrichment.mkdir()
    con.execute(f"""COPY (SELECT 'glue' AS alias, 'nyu-mll/glue' AS canonical, 'resolved' AS status)
                    TO '{enrichment / "dataset_aliases.parquet"}' (FORMAT parquet)""")
    from modellineage.acquisition.enrich import PAPER_COLUMNS
    from modellineage.common.duck import write_records_parquet

    write_records_parquet(  # github_repo all NULL: once inferred as JSON and broke the transform
        [
            {
                "arxiv_id": "2401.00002",
                "title": "Enriched",
                "published_at": "2024-01-03",
                "upvotes": 2,
                "github_repo": None,
            }
        ],
        enrichment / "papers.parquet",
        PAPER_COLUMNS,
    )
    manifest = {
        "repo": "test",
        "resolved_sha": "synthetic",
        "downloaded_at_utc": "n/a",
        "files": {k: [str(raw / f"{k}.parquet")] for k in ("models", "datasets", "arxiv_papers")},
    }
    (raw / "manifest.json").write_text(json.dumps(manifest))
    return {"manifest": manifest, "enrichment": enrichment, "tmp": tmp_path}
