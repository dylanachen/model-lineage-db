"""Reading SQL from files.

Two jobs:

* `split_statements` turns a script (e.g. a schema file) into individual statements.
* `load_query` reads an annotated workload query from `sql/queries/`. Each query file starts
  with a comment header that the experiment runner and the UI both use::

      -- name: q01_top_models_for_task
      -- question: Which models are most downloaded for a task since a given date?
      -- param: task str text-generation
      -- param: since date 2025-01-01
      -- param: k int 20
      SELECT ... WHERE t.name = %(task)s AND m.created_at >= %(since)s LIMIT %(k)s;

  Placeholders use PyMySQL's `%(name)s` style, so a literal `%` in SQL must be written `%%`.
"""

from __future__ import annotations

import datetime as dt
import re
from dataclasses import dataclass, field
from pathlib import Path

PARAM_TYPES = {"str", "int", "float", "date"}


def split_statements(script: str) -> list[str]:
    """Split a SQL script on semicolons that are not inside quotes or comments.

    Comments are preserved inside statements; statements that contain only comments are dropped.
    Stored-program `DELIMITER` syntax is not supported (the project does not need it).
    """
    statements: list[str] = []
    buf: list[str] = []
    i, n = 0, len(script)
    quote: str | None = None

    while i < n:
        ch = script[i]
        nxt = script[i + 1] if i + 1 < n else ""

        if quote:  # inside '...', "...", or `...`
            buf.append(ch)
            if ch == "\\" and quote != "`" and nxt:
                buf.append(nxt)
                i += 2
                continue
            if ch == quote:
                if nxt == quote:  # doubled quote escape
                    buf.append(nxt)
                    i += 2
                    continue
                quote = None
            i += 1
            continue

        if ch in ("'", '"', "`"):
            quote = ch
            buf.append(ch)
        elif ch == "-" and nxt == "-" and (i + 2 >= n or script[i + 2] in " \t\r\n") or ch == "#":
            end = script.find("\n", i)
            end = n if end == -1 else end
            buf.append(script[i:end])
            i = end
            continue
        elif ch == "/" and nxt == "*":
            end = script.find("*/", i + 2)
            end = n if end == -1 else end + 2
            buf.append(script[i:end])
            i = end
            continue
        elif ch == ";":
            _flush(buf, statements)
            buf = []
        else:
            buf.append(ch)
        i += 1

    _flush(buf, statements)
    return statements


def _flush(buf: list[str], out: list[str]) -> None:
    text = "".join(buf).strip()
    if text and _strip_comments(text).strip():
        out.append(text)


def _strip_comments(text: str) -> str:
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
    return re.sub(r"(--\s|#).*", "", text)


@dataclass(frozen=True)
class Param:
    name: str
    type: str
    default: str | None = None

    def convert(self, value: object) -> object:
        """Convert a raw value (e.g. from a TOML file or a text box) to this param's type."""
        if value is None:
            return None
        if self.type == "int":
            return int(value)
        if self.type == "float":
            return float(value)
        if self.type == "date":
            return value if isinstance(value, dt.date) else dt.date.fromisoformat(str(value))
        return str(value)


@dataclass(frozen=True)
class Query:
    name: str
    question: str
    sql: str
    path: Path | None = None
    params: tuple[Param, ...] = field(default_factory=tuple)

    def defaults(self) -> dict[str, object]:
        return {p.name: p.convert(p.default) for p in self.params if p.default is not None}

    def bind(self, overrides: dict[str, object] | None = None) -> dict[str, object]:
        """Defaults merged with overrides, all converted to declared types."""
        values: dict[str, object] = dict(self.defaults())
        declared = {p.name: p for p in self.params}
        for key, value in (overrides or {}).items():
            if key not in declared:
                raise KeyError(f"{self.name}: unknown parameter '{key}'")
            values[key] = declared[key].convert(value)
        missing = [p.name for p in self.params if p.name not in values]
        if missing:
            raise KeyError(f"{self.name}: missing value for parameter(s) {missing}")
        return values


_HEADER = re.compile(r"^--\s*(name|question|param):\s*(.+?)\s*$")


def parse_query(text: str, path: Path | None = None) -> Query:
    """Parse an annotated query (see module docstring)."""
    meta: dict[str, str] = {}
    params: list[Param] = []
    body: list[str] = []
    in_header = True

    for line in text.splitlines():
        match = _HEADER.match(line.strip()) if in_header else None
        if match:
            key, value = match.groups()
            if key == "param":
                parts = value.split(maxsplit=2)
                if len(parts) < 2 or parts[1] not in PARAM_TYPES:
                    raise ValueError(
                        f"bad param line {line!r}; expected: -- param: NAME TYPE [DEFAULT]"
                    )
                params.append(Param(parts[0], parts[1], parts[2] if len(parts) == 3 else None))
            else:
                meta[key] = value
            continue
        if in_header and (not line.strip() or line.strip().startswith("--")):
            continue  # blank lines / free comments inside the header block
        in_header = False
        body.append(line)

    statements = split_statements("\n".join(body))
    if len(statements) != 1:
        raise ValueError(
            f"{path or 'query'}: expected exactly one SQL statement, got {len(statements)}"
        )

    name = meta.get("name") or (path.stem if path else "query")
    return Query(
        name=name,
        question=meta.get("question", ""),
        sql=statements[0],
        path=path,
        params=tuple(params),
    )


def load_query(path: str | Path) -> Query:
    path = Path(path)
    return parse_query(path.read_text(encoding="utf-8"), path)


def load_queries(directory: str | Path) -> list[Query]:
    """All annotated queries in a directory, ordered by file name."""
    return [load_query(p) for p in sorted(Path(directory).glob("*.sql"))]
