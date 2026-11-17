"""Check the CSV contract at the DuckDB-to-MySQL boundary."""

import uuid

import duckdb
import pytest

from modellineage.common.db import fetch
from modellineage.common.duck import copy_to_csv
from modellineage.database.load_tables import load_csv


def test_csv_round_trip_preserves_text_and_nulls(mysql_conn, tmp_path):
    table = f"test_csv_{uuid.uuid4().hex[:8]}"
    fetch(mysql_conn, f"CREATE TABLE `{table}` (id INT PRIMARY KEY, value TEXT NULL)")
    values = [None, "NULL", "", 'say "hi"', "a\\b", "line one\nline two", "模型"]
    try:
        path = tmp_path / "values.csv"
        with duckdb.connect() as conn:
            conn.execute("CREATE TABLE records (id INTEGER, value VARCHAR)")
            conn.executemany("INSERT INTO records VALUES (?, ?)", list(enumerate(values, 1)))
            assert copy_to_csv(conn, "SELECT * FROM records ORDER BY id", path) == len(values)
        loaded, warnings = load_csv(mysql_conn, table, path)
        assert loaded == len(values)
        assert warnings == []
        assert [
            row[0] for row in fetch(mysql_conn, f"SELECT value FROM `{table}` ORDER BY id")[1]
        ] == values

        path.write_text('"id","unknown_column"\n"1","bad"\n')
        with pytest.raises(ValueError, match="columns not in table"):
            load_csv(mysql_conn, table, path)
        assert fetch(mysql_conn, f"SELECT COUNT(*) FROM `{table}`")[1][0][0] == len(values)
    finally:
        fetch(mysql_conn, f"DROP TABLE `{table}`")
