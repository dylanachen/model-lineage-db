"""Present all physical-design experiments with recorded evidence and optional live runs."""

from __future__ import annotations

from textwrap import fill

import pandas as pd
import pymysql
import streamlit as st

from modellineage.app.comparisons import (
    EXPERIMENTS,
    ComparisonResult,
    live_comparison,
    recorded_comparison,
)
from modellineage.common import db
from modellineage.common.config import load_settings
from modellineage.experiments.spec import ExperimentSpec, Variant


def variant_changes(variant: Variant) -> list[str]:
    changes = [f"Add {index.table}({index.columns})" for index in variant.indexes]
    changes += [f"Hide {index.table}.{index.name}" for index in variant.invisible]
    changes += [f"{name} = {value}" for name, value in variant.session.items()]
    changes += [
        f"{h.table}.{h.column}: {h.buckets} histogram buckets"
        if h.buckets
        else f"No histogram on {h.table}.{h.column}"
        for h in variant.histograms
    ]
    return changes or ["Existing primary, unique, and foreign-key indexes"]


def plan_tables(node: object) -> list[dict]:
    """Find table access operations in nested MySQL JSON plans."""
    if isinstance(node, dict):
        found = [node] if "table_name" in node and "access_type" in node else []
        return found + [table for value in node.values() for table in plan_tables(value)]
    if isinstance(node, list):
        return [table for item in node for table in plan_tables(item)]
    return []


def show_comparison(result: ComparisonResult, spec: ExperimentSpec, params: dict) -> None:
    st.subheader("Query Time")
    st.caption(result.source)
    rows = [
        {
            "Design": design.label,
            "Median (ms)": design.summary["median_ms"],
            "Min (ms)": design.summary["min_ms"],
            "Max (ms)": design.summary["max_ms"],
            "Result Rows": design.summary["rows_returned"],
        }
        for design in result.designs
    ]
    labels = [fill(row["Design"], width=24, break_on_hyphens=False) for row in rows]
    row_height = max(44, max(label.count("\n") + 1 for label in labels) * 14 + 12)
    text_color = "#fafafa" if st.context.theme.type == "dark" else "#31333f"
    st.vega_lite_chart(
        pd.DataFrame(rows).assign(Label=labels),
        {
            "autosize": {"type": "fit-x", "contains": "padding", "resize": True},
            "layer": [
                {"mark": {"type": "bar", "color": "#e9a23b", "height": 24}},
                {
                    "mark": {"type": "text", "align": "left", "dx": 5, "color": text_color},
                    "encoding": {"text": {"field": "Median (ms)", "format": ".3f"}},
                },
            ],
            "encoding": {
                "x": {
                    "field": "Median (ms)",
                    "type": "quantitative",
                    "scale": {"domain": [0, max(row["Median (ms)"] for row in rows) * 1.4]},
                },
                "y": {
                    "field": "Label",
                    "type": "nominal",
                    "sort": None,
                    "axis": {
                        "labelExpr": r"split(datum.label, '\n')",
                        "labelLimit": 0,
                        "labelLineHeight": 14,
                        "labelOverlap": False,
                        "title": None,
                    },
                },
                "tooltip": [
                    {"field": "Design", "type": "nominal"},
                    {"field": "Median (ms)", "type": "quantitative", "format": ".3f"},
                    {"field": "Min (ms)", "type": "quantitative", "format": ".3f"},
                    {"field": "Max (ms)", "type": "quantitative", "format": ".3f"},
                ],
            },
            "height": {"step": row_height},
        },
        width="stretch",
    )
    st.caption(
        "Lower is faster. Query execution and fetching only; "
        "setup and plan collection are excluded."
    )
    if result.verified:
        st.success(
            f"All warm-up and measured runs returned the same {len(result.rows):,} rows "
            "in the same order."
        )
    else:
        st.caption("Saved experiment results. Run a live comparison to check every answer again.")

    if result.columns == ["model_count", "total_downloads_30d"]:
        st.subheader("Filter Estimates")
        estimates = []
        for design in result.designs:
            for table in plan_tables(design.plan):
                if table.get("table_name") == "m":
                    estimates.append(
                        {
                            "Design": design.label,
                            "Estimated Matches": table.get("rows_produced_per_join"),
                            "Actual Matches": result.rows[0][0],
                            "Access": table.get("access_type"),
                            "Chosen Index": table.get("key", "None"),
                        }
                    )
        st.dataframe(pd.DataFrame(estimates), hide_index=True, width="stretch")
        st.caption(
            "Estimated matches come from MySQL’s JSON plan. Actual matches are the "
            "model count returned by the aggregate, not its single output row."
        )

    st.subheader("SQL")
    st.code(
        spec.query.sql, language="sql", height=min(320, 24 * len(spec.query.sql.splitlines()) + 20)
    )
    st.subheader("Designs Compared")
    st.table(
        pd.DataFrame(
            [
                {"Design": variant.label if index == 0 else "", "Changes": change}
                for variant in spec.variants
                for index, change in enumerate(variant_changes(variant))
            ]
        )
    )
    st.subheader("Execution Plans")
    plan_type = st.selectbox("Plan Type", ["Estimated Plan", "Measured Plan"])
    st.caption(
        "Measured plans execute separately from the timing chart. Compare access paths, "
        "rows, and loops before attributing a timing difference to a design."
    )
    # Two columns keep larger experiments readable without squeezing four plans together.
    for start in range(0, len(result.designs), 2):
        for column, design in zip(st.columns(2), result.designs[start : start + 2], strict=False):
            with column:
                st.markdown(f"**{design.label}**")
                plan = design.tree if plan_type == "Estimated Plan" else design.analyze
                st.code(plan, language="text", height=320)
    with st.expander("Run Details"):
        st.markdown("**Inputs**")
        st.table({"Parameter": list(params), "Value": [str(value) for value in params.values()]})
        st.caption(
            f"{spec.warmup} warm-up and {spec.repetitions} measured runs per design, in spec order."
        )
        st.markdown("**Timings**")
        st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")
        st.markdown("**Work Counters**")
        st.dataframe(
            pd.DataFrame(
                [
                    {
                        "Design": d.label,
                        "Key Reads": d.summary["Handler_read_key"],
                        "Next Index Reads": d.summary["Handler_read_next"],
                        "Previous Index Reads": d.summary["Handler_read_prev"],
                        "Sequential Reads": d.summary["Handler_read_rnd_next"],
                        "Rows Sorted": d.summary["Sort_rows"],
                        "Sort Merge Passes": d.summary["Sort_merge_passes"],
                    }
                    for d in result.designs
                ]
            ),
            hide_index=True,
            width="stretch",
        )
        st.caption(
            "Session counter changes from one measured execution, not the sum of repeated runs. "
            "Sequential reads can include internal temporary tables."
        )

        if result.columns:
            st.markdown("**Query Results**")
            st.caption(f"Showing {min(len(result.rows), 100):,} of {len(result.rows):,} rows.")
            st.dataframe(
                pd.DataFrame(result.rows[:100], columns=result.columns),
                hide_index=True,
                width="stretch",
            )
        st.markdown("**Measurement Setup**")
        st.caption(
            "Live runs restore temporary indexes, visibility, histograms, and session settings. "
            "MySQL refreshes the timestamp when restoring a histogram."
        )
        st.caption(f"Specification: experiments/specs/{spec.name}.toml")
        if spec.session:
            st.caption(
                "Shared Session Settings: "
                + ", ".join(f"{name} = {value}" for name, value in spec.session.items())
            )
        st.json(result.environment, expanded=False)
        for design in result.designs:
            st.markdown(f"**{design.label}**")
            st.json({"setup": design.changes, "timings": design.timings}, expanded=False)


def index_panel() -> None:
    st.markdown(":orange[**Query Performance**]")
    st.title("Index Comparisons")
    st.write("Compare how indexes, statistics, and sort memory change the work MySQL does.")
    names = [experiment.title for experiment in EXPERIMENTS]
    key = "comparison.experiment"
    experiment_column, scenario_column = st.columns(2)
    with experiment_column:
        title = st.selectbox(
            "Experiment",
            names,
            index=names.index(st.session_state.get(key, names[0])),
            key="input.comparison.experiment",
        )
    st.session_state[key] = title
    experiment = EXPERIMENTS[names.index(title)]
    spec = experiment.spec
    condition = spec.conditions[0]
    if len(spec.conditions) > 1:
        labels = [condition.label.title() for condition in spec.conditions]
        condition_key = f"comparison.condition.{experiment.name}"
        with scenario_column:
            label = st.selectbox(
                "Scenario",
                labels,
                index=labels.index(st.session_state.get(condition_key, labels[0])),
                key=f"input.{condition_key}",
            )
        st.session_state[condition_key] = label
        condition = spec.conditions[labels.index(label)]
    st.write(experiment.question)
    params = spec.query.bind({**spec.params, **condition.params})
    result_key = f"comparison.result.{experiment.name}.{condition.label}"
    run_column, reset_column = st.columns([1, 1], vertical_alignment="center")
    if run_column.button(
        "Run Live Comparison",
        type="primary",
        help="Temporarily applies each experiment design and restores it afterward. "
        "Pause other database work; index setup can take several minutes.",
    ):
        try:
            with st.status("Running Comparison", expanded=True) as status:
                result = live_comparison(
                    experiment,
                    condition,
                    lambda: db.open_connection(load_settings().mysql),
                    lambda message: status.update(label=message),
                )
                status.update(label="Comparison Complete", state="complete", expanded=False)
            st.session_state[result_key] = result
        except (pymysql.MySQLError, RuntimeError, ValueError) as exc:
            st.error(str(exc))
    if result_key in st.session_state:
        reset_column.button(
            "Show Recorded Run", on_click=st.session_state.pop, args=(result_key, None)
        )
    st.info(experiment.watch)
    result = st.session_state.get(result_key)
    if result is None:
        try:
            result = recorded_comparison(experiment, condition)
        except (OSError, ValueError, KeyError) as exc:
            st.error(f"Recorded evidence is unavailable: {exc}")
    if result is not None:
        show_comparison(result, spec, params)
