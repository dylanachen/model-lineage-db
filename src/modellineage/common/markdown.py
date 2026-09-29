"""Markdown rendering for generated reports (profiling report, experiment summaries)."""

from __future__ import annotations

from collections.abc import Sequence


def fmt(value: object, max_len: int = 90) -> str:
    """Render one cell: thousands separators for numbers, escaped pipes, truncated long text."""
    if value is None:
        return "NULL"
    if isinstance(value, bool):
        return str(value)
    if isinstance(value, int):
        return f"{value:,}"
    if isinstance(value, float):
        return f"{value:,.4g}" if abs(value) < 1e6 else f"{value:,.0f}"
    text = str(value).replace("|", "\\|").replace("\n", " ")
    return text if len(text) <= max_len else text[: max_len - 3] + "..."


def table(columns: Sequence[str], rows: Sequence[Sequence[object]], limit: int | None = 25) -> str:
    """A GitHub-flavored Markdown table; notes how many rows were omitted beyond `limit`."""
    if not rows:
        return "_(no rows)_\n"
    shown = rows if limit is None else rows[:limit]
    lines = [
        "| " + " | ".join(columns) + " |",
        "|" + "---|" * len(columns),
        *("| " + " | ".join(fmt(v) for v in row) + " |" for row in shown),
    ]
    if limit is not None and len(rows) > limit:
        lines.append(f"\n_...{len(rows) - limit:,} more rows not shown_")
    return "\n".join(lines) + "\n"
