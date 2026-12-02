"""Streamlit pages for workload queries, plans, and design comparisons. Run with make app."""

from __future__ import annotations

import datetime as dt
import time
from functools import partial

import pandas as pd
import pymysql
import streamlit as st

from modellineage.app.catalog import QUERY_PAGES, QUERY_PROFILES, SECTION_COLORS
from modellineage.app.comparison_page import index_panel
from modellineage.app.guide import how_it_works
from modellineage.app.overview import overview
from modellineage.common.config import SQL_DIR, load_settings
from modellineage.common.db import connect, fetch
from modellineage.common.sqlfiles import Param, Query, load_queries

st.set_page_config(page_title="Model Lineage Explorer", layout="wide")
settings = load_settings()


def run(sql: str, params: dict | None = None) -> tuple[list[str], list[tuple], float]:
    with connect(settings.mysql) as conn:
        started = time.perf_counter()
        columns, rows = fetch(conn, sql, params)
        return columns, rows, (time.perf_counter() - started) * 1000


PARAM_LABELS = {
    "task": "Task",
    "since": "Created Since",
    "k": "Results to Show",
    "model": "Starting Model (owner/model)",
    "max_depth": "Generations to Follow",
    "fragment": "Name Contains",
    "offset": "Rows to Skip",
    "as_of": "Comparison End Date",
    "weeks": "Weeks Earlier",
    "snapshot_date": "Snapshot Date",
}

COLUMN_LABELS = {
    "hub_id": "Model",
    "arxiv_id": "arXiv ID",
    "downloads_30d": "30-Day Downloads",
    "downloads_all_time": "All-Time Downloads",
    "total_downloads_30d": "Combined 30-Day Downloads",
    "downloads_start": "30-Day Downloads at Start",
    "downloads_end": "30-Day Downloads at End",
    "download_change": "Change in 30-Day Downloads",
    "base_models": "Distinct Base Models",
}


def param_input(param: Param, key: str) -> object:
    default = param.convert(param.default) if param.default is not None else None
    default = st.session_state.get(key, default)
    widget_key = f"input.{key}"
    label = PARAM_LABELS.get(param.name, param.name)
    if key == "q06_top_authors_per_task.k":
        label = "Authors per Task"
    if param.type == "int":
        value = st.number_input(
            label,
            value=default or 0,
            min_value=1 if param.name == "weeks" else 0,
            max_value=64 if param.name == "max_depth" else None,
            step=1,
            key=widget_key,
        )
    elif param.type == "float":
        value = st.number_input(label, value=default or 0.0, key=widget_key)
    elif param.type == "date":
        value = st.date_input(label, value=default or dt.date.today(), key=widget_key)
    else:
        value = st.text_input(label, value=default or "", key=widget_key)
    # Retain inputs while their widgets are absent on another page.
    st.session_state[key] = value
    return value


def query_page(query: Query, title: str, note: str, section: str) -> None:
    st.markdown(f":{SECTION_COLORS[section]}[**{section}**]")
    st.title(title)
    st.caption(f"Workload Q{int(query.name[1:3])}")
    st.markdown(note)
    st.subheader("Inputs")

    values: dict[str, object] = {}
    for param, column in zip(query.params, st.columns(max(len(query.params), 1)), strict=False):
        with column:
            values[param.name] = param_input(param, f"{query.name}.{param.name}")
    params = query.bind(values)
    result_key, plan_key = f"result.{query.name}", f"plan.{query.name}"

    if st.button("Run Query", type="primary"):
        with st.spinner("Running query…"):
            names, rows, ms = run(query.sql, params)
        st.session_state[result_key] = (params, names, rows, ms)
        st.session_state.pop(plan_key, None)

    st.subheader("Results")
    result = st.session_state.get(result_key)
    if result is not None and result[0] == params:
        _, names, rows, ms = result
        st.caption(f"{len(rows):,} rows · {ms:,.1f} ms for this execution")
        if not rows:
            st.info("No matches for these inputs. Adjust the filters and run the query again.")
        st.dataframe(
            pd.DataFrame(rows, columns=names),
            column_config={
                name: COLUMN_LABELS.get(name, name.replace("_", " ").title()) for name in names
            },
            hide_index=True,
            width="stretch",
        )
    else:
        st.caption("Choose the inputs above and select Run Query to see results.")

    st.divider()
    st.subheader("Query Structure")
    profile = QUERY_PROFILES[query.name]
    st.table({"Property": list(profile), "Description": list(profile.values())})
    st.subheader("SQL")
    st.caption("This is the statement used by Run Query, with the inputs above.")
    st.code(query.sql, language="sql", height=min(360, 24 * len(query.sql.splitlines()) + 20))

    st.subheader("Execution Plan")
    st.write("See how MySQL finds and combines the rows for this query.")
    modes = {"Estimated Plan": "EXPLAIN FORMAT=TREE", "Measured Plan": "EXPLAIN ANALYZE"}
    mode_key = f"mode.{query.name}"
    mode_column, action_column = st.columns([3, 1], vertical_alignment="bottom")
    with mode_column:
        mode = st.selectbox(
            "Plan Type",
            list(modes),
            index=list(modes).index(st.session_state.get(mode_key, "Estimated Plan")),
            key=f"input.{mode_key}",
        )
        st.session_state[mode_key] = mode
    with action_column:
        show_plan = st.button("Show Plan", width="stretch")
    if mode == "Estimated Plan":
        st.caption("Shows optimizer estimates without executing the SELECT.")
    else:
        st.caption("Executes the query again and reports actual rows, loops, and timings.")
    if show_plan:
        with st.spinner("Reading execution plan…"):
            _, rows, _ = run(f"{modes[mode]} {query.sql}", params)
        st.session_state[plan_key] = (params, mode, "\n".join(str(r[0]) for r in rows))
    plan = st.session_state.get(plan_key)
    if plan is not None and plan[:2] == (params, mode):
        st.code(plan[2], language="text", height=min(420, 24 * len(plan[2].splitlines()) + 20))
    else:
        st.caption("Select Show Plan to inspect this query with the current inputs.")


def main() -> None:
    available = {q.name: q for q in load_queries(SQL_DIR / "queries")}
    query_pages = {}
    sections = {}
    for section, queries in QUERY_PAGES.items():
        sections[section] = []
        for name, title, note in queries:
            page = st.Page(
                partial(query_page, available[name], title, note, section),
                title=title,
                url_path=name,
            )
            query_pages[name] = page
            sections[section].append(page)
    overview_page = st.Page(partial(overview, query_pages), title="Overview", default=True)
    comparison = st.Page(index_panel, title="Index Comparisons", url_path="indexes")
    query_pages["indexes"] = comparison
    sections["Query Performance"].append(comparison)
    guide = st.Page(
        partial(how_it_works, available["q08_top_models_in_week"]),
        title="How It Works",
        url_path="how_it_works",
    )
    registered = [overview_page, guide, *(p for pages in sections.values() for p in pages)]
    page = st.navigation(registered, position="hidden")
    st.html("""
        <style>
        [data-testid="stStatusWidgetRunningIcon"] { display: none; }
        .st-key-overview_nav [data-testid="stPageLink"] p,
        .st-key-guide_nav [data-testid="stPageLink"] p {
            font-size: 1.2rem;
            font-weight: 600;
        }
        .st-key-query_nav { padding-left: 0.5rem; }
        </style>
    """)
    with st.sidebar:
        with st.container(key="overview_nav"):
            st.page_link(overview_page, label="Overview", width="stretch")
        with st.container(key="guide_nav"):
            st.page_link(guide, label="How It Works", width="stretch")
        st.divider()
        with st.container(key="query_nav"):
            for section, pages in sections.items():
                st.markdown(f":{SECTION_COLORS[section]}[**{section}**]")
                for item in pages:
                    st.page_link(item, label=item.title, width="stretch")
    try:
        page.run()
    except pymysql.MySQLError as exc:
        st.error(f"Database error: {exc}")


if __name__ == "__main__":
    main()
