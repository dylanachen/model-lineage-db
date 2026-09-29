"""Data-cleaning rules for the transform phase, each grounded in the profiling report.

Kept separate from the SQL so every rule is visible in one place, unit-tested, and easy to cite
in the report. Numbers in comments refer to the profiling run on hub-stats @ e7b6edf2.
"""

from __future__ import annotations

# ---- lineage ------------------------------------------------------------------------------
# baseModels.relation values observed (exactly these four; one relation per child model).
DERIVATIONS = ("finetune", "adapter", "quantized", "merge")

# ---- papers -------------------------------------------------------------------------------
# Cited by the default model-card template, not by the model authors (396,067 models).
TEMPLATE_ARXIV_IDS = frozenset({"1910.09700"})
MAX_ARXIV_ID_LEN = 32

# ---- datasets -----------------------------------------------------------------------------
# `dataset:` values that name a loading script / builder, not a dataset on the Hub.
PLACEHOLDER_DATASETS = frozenset(
    {
        "imagefolder",
        "audiofolder",
        "videofolder",
        "generator",
        "custom",
        "json",
        "csv",
        "parquet",
        "text",
        "arrow",
        "pandas",
        "webdataset",
        "none",
        "null",
    }
)

# ---- models -------------------------------------------------------------------------------
# safetensors totals above this are corrupt (max observed 3.9e16); largest real models ~1e12.
MAX_PARAM_COUNT = 10**13
MAX_HUB_ID_LEN = 160  # observed max 139 (models), 123 (datasets)
MAX_NAME_LEN = 64  # author / task / library / license names

# ---- snapshots ----------------------------------------------------------------------------
# Models tracked in model_snapshot: ~50k models x 113 weekly snapshots ~= 5.6M rows at most.
SNAPSHOT_MIN_ALL_TIME_DOWNLOADS = 10_000

# ---- tags ---------------------------------------------------------------------------------
MAX_TAG_LEN = 255  # observed max 1,246; longer tags are dropped and counted

# Heuristic tag classes, checked in this order; anything else is "other". Task and library
# names are added at run time from the distinct pipeline_tag / library_name values.
COMPAT_TAGS = frozenset(
    {
        "endpoints_compatible",
        "text-generation-inference",
        "text-embeddings-inference",
        "autotrain_compatible",
        "inference_endpoints",
        "model-index",
        "has_space",
        "custom_code",
        "deploy",
        "sagemaker",
    }
)
FORMAT_TAGS = frozenset(
    {
        "safetensors",
        "gguf",
        "ggml",
        "onnx",
        "tensorboard",
        "coreml",
        "tflite",
        "openvino",
        "jax",
        "tf",
        "pytorch",
        "keras",
        "mlx",
        "exl2",
        "awq",
        "gptq",
        "bitsandbytes",
        "4-bit",
        "8-bit",
        "fp8",
        "int8",
        "int4",
    }
)
TRAINING_TAGS = frozenset(
    {
        "generated_from_trainer",
        "trl",
        "sft",
        "dpo",
        "grpo",
        "orpo",
        "ppo",
        "unsloth",
        "lora",
        "qlora",
        "peft",
        "axolotl",
        "mergekit",
        "merge",
        "fine-tuned",
        "finetuned",
        "distillation",
    }
)
# ISO 639-1 language codes, as used by the Hub's (unprefixed) language tags.
LANGUAGE_CODES = frozenset(
    "aa ab ae af ak am an ar as av ay az ba be bg bh bi bm bn bo br bs ca ce ch co cr cs cu "
    "cv cy da de dv dz ee el en eo es et eu fa ff fi fj fo fr fy ga gd gl gn gu gv ha he hi "
    "ho hr ht hu hy hz ia id ie ig ii ik io is it iu ja jv ka kg ki kj kk kl km kn ko kr ks "
    "ku kv kw ky la lb lg li ln lo lt lu lv mg mh mi mk ml mn mr ms mt my na nb nd ne ng nl "
    "nn no nr nv ny oc oj om or os pa pi pl ps pt qu rm rn ro ru rw sa sc sd se sg si sk sl "
    "sm sn so sq sr ss st su sv sw ta te tg th ti tk tl tn to tr ts tt tw ty ug uk ur uz ve "
    "vi vo wa wo xh yi yo za zh zu".split()
)
TAG_TYPES = ("compat", "format", "training", "task", "library", "language", "other")


def classify_tag(
    tag: str, tasks: frozenset[str] = frozenset(), libraries: frozenset[str] = frozenset()
) -> str:
    """Tag class for a free-form tag (first matching rule wins)."""
    t = tag.lower()
    if t in COMPAT_TAGS:
        return "compat"
    if t in FORMAT_TAGS:
        return "format"
    if t in TRAINING_TAGS:
        return "training"
    if t in tasks:
        return "task"
    if t in libraries:
        return "library"
    if t in LANGUAGE_CODES:
        return "language"
    return "other"


def tag_type_sql(column: str, tasks_table: str, libraries_table: str) -> str:
    """The same classification as a DuckDB CASE expression (keeps SQL and Python in sync)."""

    def in_set(values: frozenset[str]) -> str:
        return "(" + ", ".join("'" + v.replace("'", "''") + "'" for v in sorted(values)) + ")"

    c = f"lower({column})"
    return (
        f"CASE WHEN {c} IN {in_set(COMPAT_TAGS)} THEN 'compat' "
        f"WHEN {c} IN {in_set(FORMAT_TAGS)} THEN 'format' "
        f"WHEN {c} IN {in_set(TRAINING_TAGS)} THEN 'training' "
        f"WHEN {c} IN (SELECT lower(name) FROM {tasks_table}) THEN 'task' "
        f"WHEN {c} IN (SELECT lower(name) FROM {libraries_table}) THEN 'library' "
        f"WHEN {c} IN {in_set(LANGUAGE_CODES)} THEN 'language' "
        "ELSE 'other' END"
    )
