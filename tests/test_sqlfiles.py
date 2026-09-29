import datetime as dt

import pytest

from modellineage.common.sqlfiles import parse_query, split_statements


def test_split_ignores_semicolons_in_quotes_and_comments():
    script = """
    -- comment; not a statement
    CREATE TABLE a (x VARCHAR(10) DEFAULT 'a;b');
    /* block; comment */ INSERT INTO a VALUES ("c;d");
    # hash comment;
    INSERT INTO a VALUES ('it''s; fine');
    """
    statements = split_statements(script)
    assert len(statements) == 3
    assert "'a;b'" in statements[0]
    assert statements[2].endswith("'it''s; fine')")


def test_split_drops_comment_only_chunks_and_handles_no_trailing_semicolon():
    assert split_statements("-- only a comment;\n") == []
    assert split_statements("SELECT 1") == ["SELECT 1"]


def test_split_handles_backslash_escapes():
    assert len(split_statements(r"SELECT 'a\';b'; SELECT 2;")) == 2


QUERY = """-- name: q_test
-- question: What is tested?
-- param: task str text-generation
-- param: since date 2025-01-01
-- param: k int 20
SELECT * FROM model WHERE t = %(task)s AND c >= %(since)s LIMIT %(k)s;
"""


def test_parse_query_header_and_body():
    q = parse_query(QUERY)
    assert q.name == "q_test"
    assert q.question == "What is tested?"
    assert [p.name for p in q.params] == ["task", "since", "k"]
    assert q.sql.startswith("SELECT") and not q.sql.endswith(";")


def test_bind_converts_types_and_rejects_unknown():
    q = parse_query(QUERY)
    values = q.bind({"k": "5"})
    assert values == {"task": "text-generation", "since": dt.date(2025, 1, 1), "k": 5}
    with pytest.raises(KeyError):
        q.bind({"nope": 1})


def test_param_without_default_must_be_bound():
    q = parse_query("-- param: model str\nSELECT %(model)s")
    with pytest.raises(KeyError):
        q.bind()
    assert q.bind({"model": "x/y"}) == {"model": "x/y"}


def test_bad_param_type_rejected():
    with pytest.raises(ValueError):
        parse_query("-- param: x decimal 1\nSELECT 1")


def test_multiple_statements_rejected():
    with pytest.raises(ValueError):
        parse_query("SELECT 1; SELECT 2;")
