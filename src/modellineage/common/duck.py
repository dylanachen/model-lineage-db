"""DuckDB helpers for working with the raw Parquet snapshot.

The raw schema is not under our control (nested types may arrive as native Parquet structs/lists
or as JSON strings), so the helpers here adapt to the column types they find instead of
hard-coding them. Profiling (phase 0) and transform (phase 2) share them.
"""

from __future__ import annotations

from pathlib import Path

import duckdb

# Where each manifest subset is exposed as a view.
VIEW_FOR_SUBSET = {"models": "models", "datasets": "datasets", "arxiv_papers": "papers"}

# CSV dialect shared with the MySQL loader (modellineage.database.load_tables). Every non-NULL value
# is quoted, NULL is the bare word NULL, embedded quotes are doubled, backslashes are literal.
CSV_NULL = "NULL"


def connect(temp_dir: Path, memory_limit: str = "4GB") -> duckdb.DuckDBPyConnection:
    """In-memory DuckDB that spills to `temp_dir` beyond `memory_limit`."""
    temp_dir.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect()
    con.execute(f"SET memory_limit = '{memory_limit}'")
    con.execute(f"SET temp_directory = '{temp_dir.as_posix()}'")
    con.execute("SET preserve_insertion_order = false")
    return con


def ident(name: str) -> str:
    """Quote an identifier for DuckDB."""
    return '"' + name.replace('"', '""') + '"'


def literal(value: str) -> str:
    """Quote a string literal for DuckDB."""
    return "'" + value.replace("'", "''") + "'"


def pick(columns: dict[str, str], *candidates: str) -> str | None:
    """First candidate column that exists (case-insensitive), else None."""
    lower = {c.lower(): c for c in columns}
    for candidate in candidates:
        if candidate.lower() in lower:
            return lower[candidate.lower()]
    return None


def register_hub_views(con: duckdb.DuckDBPyConnection, manifest: dict) -> dict[str, dict[str, str]]:
    """Create views models / datasets / papers over the manifest's files.

    Returns {view: {column: type}} for the views that could be created.
    """
    schemas: dict[str, dict[str, str]] = {}
    for subset, view in VIEW_FOR_SUBSET.items():
        paths = manifest.get("files", {}).get(subset) or []
        if not paths:
            continue
        file_list = ", ".join(literal(Path(p).as_posix()) for p in paths)
        con.execute(
            f"CREATE OR REPLACE VIEW {view} AS "
            f"SELECT * FROM read_parquet([{file_list}], union_by_name = true)"
        )
        schemas[view] = {row[0]: row[1] for row in con.execute(f"DESCRIBE {view}").fetchall()}
    return schemas


def string_list_expr(column: str, column_type: str) -> str:
    """Expression yielding VARCHAR[] whether the column is a native list or a JSON string."""
    if column_type.endswith("[]"):
        return ident(column)
    return f"from_json({ident(column)}, '[\"VARCHAR\"]')"


def base_model_edges_sql(id_column: str, base_column: str, base_type: str) -> str:
    """SELECT producing (child, relation, parent) rows from the `baseModels` field.

    Supports a single {models: [{id}], relation} object, a list of such objects, or JSON text.
    """
    b, idc, upper = ident(base_column), ident(id_column), base_type.upper()
    if upper.startswith("STRUCT"):
        unnest_objects = upper.endswith("]")
        src = (
            f"SELECT {idc} AS child, unnest({b}) AS bm FROM models WHERE {b} IS NOT NULL"
            if unnest_objects
            else f"SELECT {idc} AS child, {b} AS bm FROM models WHERE {b} IS NOT NULL"
        )
        return f"""
            WITH src AS ({src}),
                 x AS (SELECT child, struct_extract(bm, 'relation') AS relation,
                              unnest(struct_extract(bm, 'models')) AS p FROM src)
            SELECT child, relation, struct_extract(p, 'id') AS parent FROM x"""
    return f"""
        WITH src AS (SELECT {idc} AS child, CAST({b} AS JSON) AS bm
                     FROM models WHERE {b} IS NOT NULL),
             x AS (SELECT child, json_extract_string(bm, '$.relation') AS relation,
                          unnest(json_extract_string(bm, '$.models[*].id')) AS parent FROM src)
        SELECT child, relation, parent FROM x"""


def _struct_literal(columns: dict[str, str]) -> str:
    return "{" + ", ".join(f"{literal(k)}: {literal(v)}" for k, v in columns.items()) + "}"


def write_records_parquet(records: list[dict], path: Path, columns: dict[str, str]) -> int:
    """Write flat dicts to Parquet with an explicit schema {column: DuckDB type}.

    The schema is required: inferring types from JSON turns an all-NULL column into type JSON,
    which later fails to combine with VARCHAR data.
    """
    import json
    import tempfile

    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        staging = Path(tmp) / "records.jsonl"
        staging.write_text("\n".join(json.dumps(r) for r in records), encoding="utf-8")
        duckdb.execute(
            f"COPY (SELECT * FROM read_json({literal(staging.as_posix())}, "
            f"format = 'newline_delimited', columns = {_struct_literal(columns)})) "
            f"TO {literal(path.as_posix())} (FORMAT parquet)"
        )
    return len(records)


def copy_to_csv(con: duckdb.DuckDBPyConnection, select_sql: str, path: Path) -> int:
    """Write a query result as a loader-compatible CSV; returns the row count.

    The SELECT's column names must equal the target MySQL table's column names. Cast booleans to
    integers and timestamps to naive `TIMESTAMP` first (MySQL rejects `true` and `+00` offsets).
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    con.execute(
        f"COPY ({select_sql}) TO {literal(path.as_posix())} "
        f"(FORMAT csv, HEADER true, DELIMITER ',', QUOTE '\"', ESCAPE '\"', "
        f"NULLSTR {literal(CSV_NULL)}, FORCE_QUOTE *)"
    )
    return con.execute(f"SELECT count(*) FROM ({select_sql})").fetchone()[0]
