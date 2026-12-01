"""Page descriptions and SQL structure used by the demo. SQL stays in sql/queries/."""

from modellineage.common.hub import HUB_STATS, WEEKLY

HUB_MODELS_URL = "https://huggingface.co/models"
BULK_METADATA_URL = f"https://huggingface.co/datasets/{HUB_STATS}"
WEEKLY_HISTORY_URL = f"https://huggingface.co/datasets/{WEEKLY}"
HUB_API_URL = "https://huggingface.co/docs/huggingface_hub/package_reference/hf_api"

# Use the same text colors in the sidebar, page labels, and overview links.
SECTION_COLORS = {
    "Explore Models": "blue",
    "Model Connections": "violet",
    "Download History": "green",
    "Query Performance": "orange",
}

QUERY_PAGES = {
    "Explore Models": [
        (
            "q01_top_models_for_task",
            "Popular Models",
            "Find the most downloaded models for a task.\n\n"
            "- The date filter uses the model's creation date.\n"
            "- Rankings use rolling 30-day downloads from the saved bulk metadata.",
        ),
        (
            "q10_model_name_search",
            "Find Models",
            "Search for text in a model's full owner/model name.\n\n"
            "- Matches are case-sensitive.\n"
            "- `%` and `_` match those characters exactly.\n"
            "- Results are ranked by rolling 30-day downloads.",
        ),
        (
            "q06_top_authors_per_task",
            "Author Rankings",
            "Find the leading publishing authors for each task.\n\n"
            "- Rolling 30-day downloads are added across each author's models within a task.\n"
            "- The limit applies to each task separately.\n"
            "- Models without a task are left out.",
        ),
    ],
    "Model Connections": [
        (
            "q03_model_family_tree",
            "Model Families",
            "Follow a model's fine-tunes, adapters, quantizations, and merges.\n\n"
            "- Generation 0 is the starting model.\n"
            "- Each model appears once, at its shortest distance from the start.\n"
            "- The query avoids cycles and stops at the chosen generation limit.",
        ),
        (
            "q02_derivatives_per_base_model",
            "Direct Derivatives",
            "Find base models with the most directly linked derivatives.\n\n"
            "- Counts are split into fine-tunes, adapters, quantizations, and merges.\n"
            "- Only immediate children count here. Use Model Families to follow later generations.",
        ),
        (
            "q04_datasets_for_task",
            "Datasets by Task",
            "Find the datasets linked to the most models for a task.\n\n"
            "- A model counts once per linked dataset.\n"
            "- Links come from declared metadata. They do not verify how a model was trained.",
        ),
        (
            "q05_paper_model_reach",
            "Paper Reach",
            "Find papers linked to the most models, including later generations.\n\n"
            "- Direct models cite the paper in their metadata.\n"
            "- Downstream models are additional descendants within the generation limit.\n"
            "- Each model counts once per paper. Direct plus downstream equals total reach.\n"
            "- Set the generation limit to 0 for direct citations only.\n"
            "- This query can take several seconds.",
        ),
        (
            "q09_quantizer_coverage",
            "Quantizer Coverage",
            "Find authors whose quantizations cover the most distinct base models.\n\n"
            "- Coverage counts direct parents that could be matched to a model in the database.\n"
            "- Several quantizations of one parent increase the model count, but not coverage.",
        ),
    ],
    "Download History": [
        (
            "q08_top_models_in_week",
            "Historical Leaderboard",
            "See which tracked models had the most downloads on a saved date.\n\n"
            "- Counts are rolling 30-day downloads recorded on that date.\n"
            "- History covers a selected group of models, not the whole Hub.\n"
            "- Dates without observations return no rows. September 23, 2026 is available.",
        ),
        (
            "q07_fastest_growing_models",
            "Download Growth",
            "Find the largest increases in rolling 30-day download counts.\n\n"
            "- The query compares two dates exactly the chosen number of weeks apart.\n"
            "- A model must have an observation on both dates and a positive change.\n"
            "- The change is a difference between rolling counts, not downloads during the gap.",
        ),
    ],
    "Query Performance": [
        (
            "q11_leaderboard_page",
            "Likes Leaderboard",
            "Browse models ordered by likes, then all-time downloads, then model ID.\n\n"
            "- Set Rows to Skip to 0 for the first page or 100000 for a deep page.\n"
            "- Use Index Comparisons to compare the first page with a deep page.\n"
            "- An available index may help the first page without helping a deep page.",
        ),
    ],
}

QUERY_PROFILES = {
    "q01_top_models_for_task": {
        "Query Type": "Filtered model ranking",
        "Filters": "Task equality and a lower bound on the creation date",
        "Joins": "Inner joins connecting models to tasks and authors",
        "Aggregation": "None",
        "Advanced SQL": "None",
        "Ordering and Limit": "Downloads descending, then model ID descending, up to k models",
    },
    "q02_derivatives_per_base_model": {
        "Query Type": "Direct derivative ranking",
        "Filters": "No explicit WHERE filter",
        "Joins": "Inner joins connecting each lineage link to its parent and child models",
        "Aggregation": "COUNT and conditional SUM, grouped by parent model",
        "Advanced SQL": "None",
        "Ordering and Limit": "Derivative count and parent ID descending, up to k bases",
    },
    "q03_model_family_tree": {
        "Query Type": "Recursive model family traversal",
        "Filters": "Starting model equality, generation limit, and a check for revisited models",
        "Joins": "Inner joins following parent-to-child links and attaching model details",
        "Aggregation": "MIN depth per model gives its shortest generation",
        "Advanced SQL": "Recursive CTE with UNION ALL and a cycle guard on each path",
        "Ordering and Limit": "Generation ascending, then downloads and ID descending, no LIMIT",
    },
    "q04_datasets_for_task": {
        "Query Type": "Dataset usage ranking",
        "Filters": "Task name equality",
        "Joins": "Inner joins through model_dataset, models, tasks, and datasets",
        "Aggregation": "COUNT of linked models, grouped by dataset",
        "Advanced SQL": "None",
        "Ordering and Limit": "Model count and dataset ID descending, up to k datasets",
    },
    "q05_paper_model_reach": {
        "Query Type": "Bounded paper reach ranking",
        "Filters": "Non-negative generation limit, with each expansion bounded by max_depth",
        "Joins": "Inner joins expanding lineage and attaching paper records",
        "Aggregation": "MIN depth per paper/model, then counts and direct/downstream SUM per paper",
        "Advanced SQL": "Recursive CTE with UNION DISTINCT and a depth bound",
        "Ordering and Limit": "Total reach descending, then arXiv ID descending, up to k papers",
    },
    "q06_top_authors_per_task": {
        "Query Type": "Author ranking within each task",
        "Filters": "Models with a task, then authors ranked at most k within each task",
        "Joins": "Inner joins attaching task names and authors to the ranked totals",
        "Aggregation": "Model COUNT and download SUM per task and author",
        "Advanced SQL": "CTEs and ROW_NUMBER partitioned by task",
        "Ordering and Limit": "Task name and rank ascending, up to k authors per task",
    },
    "q07_fastest_growing_models": {
        "Query Type": "Comparison between historical download counts",
        "Filters": "Exact snapshot dates, positive weeks, and a positive download change",
        "Joins": "Inner self-join of model_snapshot, then an inner join to model",
        "Aggregation": "None",
        "Advanced SQL": "DATE_SUB and signed subtraction compare rolling download counts",
        "Ordering and Limit": "Download change and model ID descending, up to k models",
    },
    "q08_top_models_in_week": {
        "Query Type": "Historical model ranking",
        "Filters": "Snapshot date equality",
        "Joins": "Inner join connecting snapshots to model names",
        "Aggregation": "None",
        "Advanced SQL": "None",
        "Ordering and Limit": "Recorded downloads and model ID descending, up to k models",
    },
    "q09_quantizer_coverage": {
        "Query Type": "Quantizer coverage ranking",
        "Filters": "Quantized child models",
        "Joins": "Inner joins connecting lineage links to child models and publishing authors",
        "Aggregation": "COUNT(DISTINCT) of parents and children, grouped by author",
        "Advanced SQL": "None",
        "Ordering and Limit": "Distinct parents and author ID descending, up to k authors",
    },
    "q10_model_name_search": {
        "Query Type": "Literal model name search",
        "Filters": "Non-empty text and a case-sensitive substring match on the full model name",
        "Joins": "None",
        "Aggregation": "None",
        "Advanced SQL": "Escaped LIKE pattern with a leading wildcard",
        "Ordering and Limit": "Downloads descending, then model ID descending, up to k models",
    },
    "q11_leaderboard_page": {
        "Query Type": "Paginated likes leaderboard",
        "Filters": "No WHERE filter",
        "Joins": "None",
        "Aggregation": "None",
        "Advanced SQL": "None",
        "Ordering and Limit": "Likes, all-time downloads, ID descending, LIMIT k OFFSET offset",
    },
}
