import csv

import duckdb

from modellineage.common import duck


def _models(con, base_models_sql):
    con.execute(
        "CREATE TABLE models AS SELECT * FROM "
        f"(VALUES ('a/child', {base_models_sql})) t(id, baseModels)"
    )


def test_edges_from_struct_and_json_agree():
    struct = "{'models': [{'_id': 'x', 'id': 'a/parent'}], 'relation': 'quantized'}"
    results = []
    for as_json in (False, True):
        con = duckdb.connect()
        _models(con, f"to_json({struct})::VARCHAR" if as_json else struct)
        col_type = con.execute("SELECT typeof(baseModels) FROM models").fetchone()[0]
        sql = duck.base_model_edges_sql("id", "baseModels", col_type)
        results.append(con.execute(sql).fetchall())
    assert results[0] == results[1] == [("a/child", "quantized", "a/parent")]


def test_string_list_expr_handles_json_text():
    con = duckdb.connect()
    con.execute("""CREATE TABLE t AS SELECT '["a","b:c"]' AS tags""")
    expr = duck.string_list_expr("tags", "VARCHAR")
    assert con.execute(f"SELECT {expr} FROM t").fetchone()[0] == ["a", "b:c"]


def test_copy_to_csv_dialect(tmp_path):
    con = duckdb.connect()
    path = tmp_path / "t.csv"
    n = duck.copy_to_csv(
        con,
        """SELECT * FROM (VALUES (1, 'say "hi"', NULL), (2, 'NULL', 'a\\b'))
                                 t(id, name, note)""",
        path,
    )
    assert n == 2
    lines = path.read_text().splitlines()
    assert lines[0] == '"id","name","note"'
    assert lines[1] == '"1","say ""hi""",NULL'  # NULL is bare, the string 'NULL' is quoted
    assert lines[2] == '"2","NULL","a\\b"'
    assert list(csv.reader(path.open()))[1][1] == 'say "hi"'


def test_write_records_parquet_uses_explicit_schema(tmp_path):
    path = tmp_path / "r.parquet"
    duck.write_records_parquet([{"a": "x", "b": None}], path, {"a": "VARCHAR", "b": "VARCHAR"})
    types = dict(row[:2] for row in duckdb.execute(f"DESCRIBE SELECT * FROM '{path}'").fetchall())
    assert types == {"a": "VARCHAR", "b": "VARCHAR"}  # not JSON for the all-NULL column


def test_empty_records_keep_the_declared_schema(tmp_path):
    path = tmp_path / "empty.parquet"
    assert duck.write_records_parquet([], path, {"name": "VARCHAR"}) == 0
    result = duckdb.execute(f"SELECT * FROM read_parquet('{path}')")
    assert result.description[0][0] == "name"
    assert result.fetchall() == []


def test_duckdb_paths_and_literals_allow_quotes(tmp_path):
    with duck.connect(tmp_path / "it's a directory") as conn:
        values = duck.sql_in(["it's", "plain"])
        assert conn.execute(f"SELECT 'it''s' IN {values}").fetchone() == (True,)
