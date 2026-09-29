"""Project configuration.

All settings come from environment variables, optionally loaded from a `.env` file at the
project root (see `.env.example`). Secrets are never hard-coded and never printed.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv


def find_project_root(start: Path | None = None) -> Path:
    """Locate the repository root (the directory containing pyproject.toml).

    Searches upward from `start` (default: the current directory), then from this file's
    location, so it works both from inside the repo and from an editable install.
    """
    for origin in (start or Path.cwd(), Path(__file__).resolve()):
        for directory in (origin, *origin.parents):
            if (directory / "pyproject.toml").is_file():
                return directory
    return Path.cwd()


PROJECT_ROOT = find_project_root()
SQL_DIR = PROJECT_ROOT / "sql"
EXPERIMENTS_DIR = PROJECT_ROOT / "experiments"


@dataclass(frozen=True)
class MySQLSettings:
    host: str = "127.0.0.1"
    port: int = 3306
    database: str = "model_lineage"
    user: str = "lineage"
    password: str = field(default="", repr=False)  # repr=False keeps it out of logs/tracebacks

    def describe(self) -> str:
        """Connection target without credentials, safe to print."""
        return f"{self.user}@{self.host}:{self.port}/{self.database}"


@dataclass(frozen=True)
class Settings:
    data_dir: Path
    hub_stats_revision: str
    hf_snapshot_repo: str | None
    mysql: MySQLSettings

    # Standard data locations. Code that writes to one of these creates it on demand.
    @property
    def raw_dir(self) -> Path:
        return self.data_dir / "raw"

    @property
    def hub_stats_dir(self) -> Path:
        return self.raw_dir / "hub-stats"

    @property
    def weekly_dir(self) -> Path:
        return self.raw_dir / "weekly"

    @property
    def weekly_slim_dir(self) -> Path:
        return self.weekly_dir / "slim"

    @property
    def enrichment_dir(self) -> Path:
        return self.raw_dir / "enrichment"

    @property
    def collector_dir(self) -> Path:
        return self.raw_dir / "collector"

    @property
    def interim_dir(self) -> Path:
        return self.data_dir / "interim"

    @property
    def processed_dir(self) -> Path:
        return self.data_dir / "processed"

    @property
    def profiling_dir(self) -> Path:
        return self.data_dir / "profiling"


def load_settings(env_file: Path | None = None) -> Settings:
    """Read settings from the environment and, if present, the project's `.env` file.

    Variables already set in the real environment take precedence over `.env` values.
    """
    load_dotenv(env_file or PROJECT_ROOT / ".env", override=False)

    data_dir = Path(os.getenv("DATA_DIR") or "data")
    if not data_dir.is_absolute():
        data_dir = PROJECT_ROOT / data_dir

    return Settings(
        data_dir=data_dir,
        hub_stats_revision=os.getenv("HUB_STATS_REVISION") or "main",
        hf_snapshot_repo=os.getenv("HF_SNAPSHOT_REPO") or None,
        mysql=MySQLSettings(
            host=os.getenv("MYSQL_HOST") or "127.0.0.1",
            port=int(os.getenv("MYSQL_PORT") or 3306),
            database=os.getenv("MYSQL_DATABASE") or "model_lineage",
            user=os.getenv("MYSQL_USER") or "lineage",
            password=os.getenv("MYSQL_PASSWORD") or "",
        ),
    )
