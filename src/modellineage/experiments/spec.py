"""Read the TOML experiment specs described in experiments/README.md."""

from __future__ import annotations

import re
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from modellineage.common.config import PROJECT_ROOT
from modellineage.common.sqlfiles import Query, load_query

_IDENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,63}$")
# Index column lists: identifiers with optional prefix length and ASC/DESC, comma-separated.
_INDEX_COLUMNS = re.compile(
    r"^\s*[A-Za-z_][A-Za-z0-9_]*(\(\d+\))?(\s+(ASC|DESC))?"
    r"(\s*,\s*[A-Za-z_][A-Za-z0-9_]*(\(\d+\))?(\s+(ASC|DESC))?)*\s*$",
    re.I,
)


def _ident(value: str, what: str) -> str:
    if not isinstance(value, str) or not _IDENT.match(value):
        raise ValueError(f"invalid {what}: {value!r}")
    return value


@dataclass(frozen=True)
class IndexDef:
    """A secondary index created for one variant and dropped afterwards."""

    table: str
    name: str
    columns: str

    def __post_init__(self) -> None:
        _ident(self.table, "table name")
        _ident(self.name, "index name")
        if not _INDEX_COLUMNS.match(self.columns):
            raise ValueError(f"invalid index column list: {self.columns!r}")

    @property
    def create_sql(self) -> str:
        return f"CREATE INDEX `{self.name}` ON `{self.table}` ({self.columns})"

    @property
    def drop_sql(self) -> str:
        return f"DROP INDEX `{self.name}` ON `{self.table}`"


@dataclass(frozen=True)
class IndexRef:
    """An existing index made INVISIBLE for one variant and restored afterwards."""

    table: str
    name: str

    def __post_init__(self) -> None:
        _ident(self.table, "table name")
        _ident(self.name, "index name")

    def visibility_sql(self, visible: bool) -> str:
        state = "VISIBLE" if visible else "INVISIBLE"
        return f"ALTER TABLE `{self.table}` ALTER INDEX `{self.name}` {state}"


@dataclass(frozen=True)
class HistogramDef:
    """Histogram bucket count for a variant; zero temporarily removes the histogram."""

    table: str
    column: str
    buckets: int = 64

    def __post_init__(self) -> None:
        _ident(self.table, "table name")
        _ident(self.column, "column name")
        if type(self.buckets) is not int or not 0 <= self.buckets <= 1024:
            raise ValueError("histogram buckets must be an integer from 0 to 1024")

    @property
    def sql(self) -> str:
        prefix = f"ANALYZE TABLE `{self.table}`"
        if self.buckets == 0:
            return f"{prefix} DROP HISTOGRAM ON `{self.column}`"
        return f"{prefix} UPDATE HISTOGRAM ON `{self.column}` WITH {self.buckets} BUCKETS"


@dataclass(frozen=True)
class Variant:
    label: str
    indexes: tuple[IndexDef, ...] = ()
    invisible: tuple[IndexRef, ...] = ()
    session: dict[str, int | str] = field(default_factory=dict)
    query: Query | None = None  # optional alternative query (e.g. with optimizer hints)
    histograms: tuple[HistogramDef, ...] = ()


@dataclass(frozen=True)
class Condition:
    label: str
    params: dict[str, object] = field(default_factory=dict)


@dataclass(frozen=True)
class ExperimentSpec:
    name: str
    title: str
    query: Query
    variants: tuple[Variant, ...]
    conditions: tuple[Condition, ...]
    params: dict[str, object] = field(default_factory=dict)
    session: dict[str, int | str] = field(default_factory=dict)
    repetitions: int = 7
    warmup: int = 1
    path: Path | None = None


def _session(raw: dict | None) -> dict[str, int | str]:
    out: dict[str, int | str] = {}
    for key, value in (raw or {}).items():
        _ident(key, "session variable")
        if not isinstance(value, int | str) or isinstance(value, bool):
            raise ValueError(f"session variable {key} must be an int or string")
        out[key] = value
    return out


def _resolve(path: str, base: Path) -> Path:
    candidate = Path(path)
    if candidate.is_absolute():
        return candidate
    return (PROJECT_ROOT / candidate) if (PROJECT_ROOT / candidate).exists() else (base / candidate)


def parse_spec(data: dict, path: Path | None = None) -> ExperimentSpec:
    base = path.parent if path else PROJECT_ROOT
    try:
        name = _ident(data["name"], "experiment name")
        query = load_query(_resolve(data["query"], base))
    except KeyError as missing:
        raise ValueError(f"experiment spec is missing required key {missing}") from None

    variants = tuple(
        Variant(
            label=v["label"],
            indexes=tuple(IndexDef(**i) for i in v.get("indexes", [])),
            invisible=tuple(IndexRef(**i) for i in v.get("invisible", [])),
            session=_session(v.get("session")),
            query=load_query(_resolve(v["query"], base)) if "query" in v else None,
            histograms=tuple(HistogramDef(**h) for h in v.get("histograms", [])),
        )
        for v in data.get("variants", [{"label": "baseline"}])
    )
    conditions = tuple(
        Condition(label=c["label"], params=dict(c.get("params", {})))
        for c in data.get("conditions", [{"label": "default"}])
    )
    labels = [v.label for v in variants]
    if len(set(labels)) != len(labels):
        raise ValueError("variant labels must be unique")
    index_names = [i.name for v in variants for i in v.indexes]
    if len(set(index_names)) != len(index_names):
        raise ValueError("each experiment index needs a unique name")

    spec = ExperimentSpec(
        name=name,
        title=data.get("title", name),
        query=query,
        variants=variants,
        conditions=conditions,
        params=dict(data.get("params", {})),
        session=_session(data.get("session")),
        repetitions=int(data.get("repetitions", 7)),
        warmup=int(data.get("warmup", 1)),
        path=path,
    )
    if spec.repetitions < 1 or spec.warmup < 0:
        raise ValueError("repetitions must be >= 1 and warmup >= 0")
    for condition in spec.conditions:  # fail fast on bad parameter names/types
        for variant in spec.variants:
            (variant.query or spec.query).bind({**spec.params, **condition.params})
    return spec


def load_spec(path: str | Path) -> ExperimentSpec:
    path = Path(path)
    with path.open("rb") as f:
        return parse_spec(tomllib.load(f), path)
