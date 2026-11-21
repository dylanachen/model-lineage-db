"""Streamlit pages for workload queries, plans, and index visibility. Run with make app."""

from __future__ import annotations

import datetime as dt
import time

import pandas as pd
import pymysql
import streamlit as st

from modellineage.common.config import SQL_DIR, load_settings
from modellineage.common.db import connect, fetch, quote_identifier
from modellineage.common.sqlfiles import Param, Query, load_queries

st.set_page_config(page_title="Model lineage explorer", layout="wide")
settings = load_settings()


def run(sql: str, params: dict | None = None) -> tuple[list[str], list[tuple], float]:
    with connect(settings.mysql) as conn:
        started = time.perf_counter()
        columns, rows = fetch(conn, sql, params)
        return columns, rows, (time.perf_counter() - started) * 1000


def param_input(param: Param, key: str) -> object:
    default = param.convert(param.default) if param.default is not None else None
    default = st.session_state.get(key, default)
    widget_key = f"input.{key}"
    if param.type == "int":
        value = st.number_input(
            param.name,
            value=default or 0,
            min_value=1 if param.name == "weeks" else 0,
            max_value=64 if param.name == "max_depth" else None,
            step=1,
            key=widget_key,
        )
    elif param.type == "float":
        value = st.number_input(param.name, value=default or 0.0, key=widget_key)
    elif param.type == "date":
        value = st.date_input(param.name, value=default or dt.date.today(), key=widget_key)
    else:
        value = st.text_input(param.name, value=default or "", key=widget_key)
    # Retain inputs while their widgets are absent on another page.
    st.session_state[key] = value
    return value


def query_page(query: Query) -> None:
    st.subheader(query.question or query.name)
    with st.expander("SQL"):
        st.code(query.sql, language="sql")

    values: dict[str, object] = {}
    for param, column in zip(query.params, st.columns(max(len(query.params), 1)), strict=False):
        with column:
            values[param.name] = param_input(param, f"{query.name}.{param.name}")
    params = query.bind(values)

    run_col, plan_col, mode_col = st.columns([1, 1, 2])
    if run_col.button("Run query", type="primary"):
        names, rows, ms = run(query.sql, params)
        st.caption(f"{len(rows):,} rows in {ms:,.1f} ms")
        st.dataframe(pd.DataFrame(rows, columns=names), width="stretch")
    mode = mode_col.radio("Plan", ["EXPLAIN FORMAT=TREE", "EXPLAIN ANALYZE"], horizontal=True)
    if plan_col.button("Show plan"):
        _, rows, _ = run(f"{mode} {query.sql}", params)
        st.code("\n".join(str(r[0]) for r in rows), language="text")


def index_panel() -> None:
    st.subheader("Physical design: index visibility")
    st.caption(
        "Invisible indexes are ignored by the optimizer but kept up to date - "
        "toggle one, then re-run a query's plan to compare."
    )
    _, tables, _ = run(
        "SELECT table_name FROM information_schema.tables "
        "WHERE table_schema = DATABASE() ORDER BY table_name"
    )
    if not tables:
        st.info("No tables yet - run `lineage-schema` and `lineage-load` first.")
        return
    table = st.selectbox("Table", [t[0] for t in tables])
    _, indexes, _ = run(
        "SELECT index_name, GROUP_CONCAT(column_name ORDER BY seq_in_index), MAX(is_visible) "
        "FROM information_schema.statistics WHERE table_schema = DATABASE() AND table_name = %s "
        "AND index_name <> 'PRIMARY' GROUP BY index_name ORDER BY index_name",
        (table,),
    )
    if not indexes:
        st.write("No secondary indexes on this table.")
    for name, cols, visible in indexes:
        wanted = st.toggle(f"`{name}` ({cols})", value=visible == "YES", key=f"vis.{table}.{name}")
        if wanted != (visible == "YES"):
            state = "VISIBLE" if wanted else "INVISIBLE"
            run(
                f"ALTER TABLE {quote_identifier(table)} "
                f"ALTER INDEX {quote_identifier(name)} {state}"
            )
            st.rerun()


def main() -> None:
    st.title("Model lineage explorer")
    try:
        run("SELECT 1")
    except pymysql.MySQLError as exc:
        st.error(f"Cannot connect to {settings.mysql.describe()}: {exc}")
        st.stop()

    available = load_queries(SQL_DIR / "queries")
    pages = [q.name for q in available] + ["Physical design"]
    choice = st.sidebar.radio("Page", pages)
    try:
        if choice == "Physical design":
            index_panel()
        else:
            query_page(next(q for q in available if q.name == choice))
    except pymysql.MySQLError as exc:
        st.error(f"Database error: {exc}")


if __name__ == "__main__":
    main()
