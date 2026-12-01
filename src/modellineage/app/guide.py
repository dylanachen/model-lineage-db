"""Explain the demo's data, SQL, plans, and timings."""

from datetime import date

import streamlit as st

from modellineage.app.catalog import BULK_METADATA_URL, HUB_API_URL, WEEKLY_HISTORY_URL
from modellineage.common.sqlfiles import Query


def how_it_works(example: Query) -> None:
    st.title("How It Works")
    st.write("Follow the data from its source to a query result, then see how MySQL did the work.")

    st.subheader("From Data to Results")
    st.html("""
        <style>
        [class*="st-key-guide_step_"] { position: relative; }
        [class*="st-key-guide_step_"]:not(.st-key-guide_step_4)::after {
            content: "";
            position: absolute;
            top: 50%;
            right: -16px;
            width: 16px;
            border-top: 1px solid #808080;
        }
        @media (max-width: 640px) {
            [class*="st-key-guide_step_"]:not(.st-key-guide_step_4)::after {
                top: 100%;
                left: 50%;
                width: 0;
                height: 16px;
                border-top: 0;
                border-left: 1px solid #808080;
            }
        }
        </style>
    """)
    steps = [
        ("Collect", "Hub data and history"),
        ("Store", "Clean and link records"),
        ("Query", "Saved SQL and inputs"),
        ("Inspect", "Rows and query plans"),
    ]
    for number, (column, (title, detail)) in enumerate(zip(st.columns(4), steps, strict=True), 1):
        with column, st.container(border=True, key=f"guide_step_{number}"):
            st.markdown(f"**{number}. {title}**")
            st.caption(detail)

    st.subheader("Data Sources")
    st.markdown(
        f"- [hub-stats]({BULK_METADATA_URL}) provides model, dataset, and paper metadata "
        "from a pinned snapshot.\n"
        f"- [Hub API]({HUB_API_URL}) lookups help resolve old dataset names "
        "and missing paper records.\n"
        f"- [Weekly Hub snapshots]({WEEKLY_HISTORY_URL}) provide historical download and like "
        "counts for tracked models."
    )
    st.caption(
        "The loader checks row counts and missing links across thirteen related MySQL tables."
    )

    st.subheader("Example: Historical Leaderboard")
    st.markdown(
        "Choose a saved date and the number of models to show. The SQL then:\n\n"
        "1. Finds snapshots on that date.\n"
        "2. Joins them to model names.\n"
        "3. Returns the highest download counts, using model ID to break ties."
    )
    sql_column, inputs_column = st.columns([3, 1])
    with sql_column:
        st.caption("Saved SQL")
        st.code(example.sql, language="sql")
    with inputs_column:
        st.caption("Example Inputs")
        st.json(
            {
                name: value.isoformat() if isinstance(value, date) else value
                for name, value in example.defaults().items()
            }
        )
    st.caption("This example shows the page defaults without running the query.")
    st.write(
        "The app passes the saved SQL and typed input values to PyMySQL. "
        "The driver escapes the values used in placeholders such as `%(snapshot_date)s`."
    )

    st.subheader("Reading a Plan")
    st.write("Query Structure describes the SQL. An execution plan shows how MySQL runs it.")
    estimated, measured = st.columns(2)
    with estimated, st.container(border=True):
        st.markdown("**Estimated Plan**")
        st.code("EXPLAIN FORMAT=TREE", language="sql")
        st.markdown("- Shows expected access paths and row counts.\n- Does not execute the SELECT.")
    with measured, st.container(border=True):
        st.markdown("**Measured Plan**")
        st.code("EXPLAIN ANALYZE", language="sql")
        st.markdown("- Runs the query again.\n- Shows actual rows, loops, and timings.")
    st.caption("Both plans use the same SQL and inputs as Run Query.")
    st.caption("Nested operations overlap, so their timings should not be added together.")

    st.subheader("Comparing Indexes")
    st.write(
        "Choose an experiment and scenario on Index Comparisons. The saved timing chart, SQL, "
        "and plans appear together. Run Live Comparison repeats every design and checks "
        "that the answers match."
    )
    st.caption(
        "Each design uses one warm-up and seven measured runs. Temporary database "
        "changes are restored afterward."
    )

    st.subheader("What the Timings Mean")
    st.table(
        {
            "Measurement": ["Query Time", "Measured Plan", "Saved Experiments"],
            "Meaning": [
                "Time to execute SQL and fetch rows, excluding connection setup and page drawing",
                "MySQL's operation timings from a separate run with measurement overhead",
                "Repeated runs saved with plans, individual timings, and server settings",
            ],
        }
    )
    st.caption(
        "Compare repeated experiment results, since cached data and other activity "
        "affect individual runs."
    )

    st.subheader("Reading Results Carefully")
    st.markdown(
        "- Relationships and citations come from published metadata and may be incomplete.\n"
        "- History covers selected models and available dates. Missing observations are not zero.\n"
        "- Rolling 30-day downloads and all-time downloads measure different periods.\n"
        "- Query results stay tied to their inputs; comparisons stay tied to their scenario."
    )

    with st.expander("Code and Evidence"):
        st.table(
            {
                "Location": [
                    "docs/design.md",
                    "sql/schema/",
                    "sql/queries/",
                    "src/modellineage/common/",
                    "src/modellineage/app/",
                    "experiments/",
                ],
                "What to Check": [
                    "Sources, the pinned revision, and cleaning decisions",
                    "Tables, keys, and relationships",
                    "Saved SQL and parameter defaults",
                    "Input conversion and database calls",
                    "Page descriptions, Query Structure profiles, and result display",
                    "Specs, saved plans, and repeated measurements",
                ],
            }
        )
