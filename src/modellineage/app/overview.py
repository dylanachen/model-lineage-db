"""Introduce the demo with starting points and a map of its query groups."""

from urllib.parse import quote

import streamlit as st

from modellineage.app.catalog import (
    BULK_METADATA_URL,
    HUB_MODELS_URL,
    QUERY_PAGES,
    SECTION_COLORS,
    WEEKLY_HISTORY_URL,
)


def query_map(pages: dict) -> None:
    st.subheader("Query Map")
    with st.container(key="query_map"):
        with st.columns([1, 2, 1])[1], st.container(border=True, key="map_root"):
            st.markdown("**Model Lineage Database**")
            st.caption("Models, relationships, and download history")
        with st.container(key="map_connector"):
            connector = (
                '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1000 30" '
                'width="1000" height="30">'
                '<path d="M500 0V15 M125 30V15H875V30 M375 15V30 M625 15V30" '
                'fill="none" stroke="#808080" stroke-width="2" /></svg>'
            )
            st.html(
                f'<img src="data:image/svg+xml,{quote(connector)}" alt="" '
                'style="display:block;width:100%;height:30px">'
            )
        for column, (section, queries) in zip(st.columns(4), QUERY_PAGES.items(), strict=True):
            with column, st.container(border=True):
                st.markdown(f":{SECTION_COLORS[section]}[**{section}**]")
                for name, title, _ in queries:
                    st.page_link(pages[name], label=f"Q{int(name[1:3])} · {title}", width="stretch")
                if section == "Query Performance":
                    st.page_link(
                        pages["indexes"], label="Tool · Index Comparisons", width="stretch"
                    )


def overview(pages: dict) -> None:
    st.html("""
        <style>
        [class*="st-key-start_card_"] { position: relative; }
        [class*="st-key-start_card_"] [data-testid="stElementContainer"]:has(
            [data-testid="stPageLink"]
        ) { position: static; }
        [class*="st-key-start_card_"] [data-testid="stPageLink"] a { position: static; }
        [class*="st-key-start_card_"] [data-testid="stPageLink"] p {
            font-size: 1.2rem;
            font-weight: 600;
        }
        [class*="st-key-start_card_"] [data-testid="stPageLink"] a::after {
            content: "";
            position: absolute;
            inset: 0;
            border-radius: 0.5rem;
            z-index: 1;
        }
        [class*="st-key-start_card_"]:hover {
            background: color-mix(in srgb, currentColor 4%, transparent);
        }
        [class*="st-key-start_card_"]:focus-within {
            outline: 2px solid currentColor;
            outline-offset: 2px;
        }
        .st-key-map_root p { text-align: center; }
        .st-key-query_map { gap: 0; }
        @media (max-width: 640px) {
            .st-key-map_connector { display: none; }
            .st-key-query_map { gap: 1rem; }
        }
        </style>
    """)
    st.title("Model Lineage Explorer")
    st.markdown(
        f"Explore [Hugging Face models]({HUB_MODELS_URL}), their relationships, "
        "and recorded download history."
    )
    st.caption("Lineage connects a model to the models it was built from.")
    st.subheader("Start Exploring")
    starting_points = [
        (
            "Find a Model",
            "Search model names and compare downloads.",
            "q10_model_name_search",
            "blue",
        ),
        (
            "Follow a Family",
            "Follow models across generations.",
            "q03_model_family_tree",
            "violet",
        ),
        (
            "Browse History",
            "View model rankings on a saved date.",
            "q08_top_models_in_week",
            "green",
        ),
    ]
    for column, (title, description, name, color) in zip(
        st.columns(3), starting_points, strict=True
    ):
        with column, st.container(border=True, key=f"start_card_{color}"):
            st.page_link(pages[name], label=f":{color}[{title}]", width="stretch")
            st.caption(description)

    st.subheader("Using the Demo")
    st.markdown(
        "1. Choose a page from the sidebar or a starting point above.\n"
        "2. Adjust the inputs and select **Run Query**.\n"
        "3. Use **Show Plan** to see how MySQL runs the query."
    )
    st.caption("Index Comparisons opens saved experiment results, with optional live reruns.")
    query_map(pages)
    st.subheader("Reading the Data")
    st.markdown(
        f"- Saved model, dataset, and paper metadata comes from [hub-stats]({BULK_METADATA_URL}).\n"
        f"- Download history comes from [weekly Hub snapshots]({WEEKLY_HISTORY_URL}) "
        "for selected models.\n"
        "- Historical queries default to September 23, 2026 and cover selected models.\n"
        "- A missing model or date may have no results.\n"
        "- Rolling 30-day downloads and all-time downloads measure different periods."
    )
