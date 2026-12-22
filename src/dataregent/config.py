"""Settings read from environment variables.

Secrets come only from the environment, never from files in the repository.
"""

from __future__ import annotations

import os
from dataclasses import dataclass

_DEFAULT_MAX_ROWS = 1000
# Long enough for an analytical query, short enough that a runaway scan does not hold the
# database for minutes.
_DEFAULT_QUERY_TIMEOUT_MS = 30_000


@dataclass(frozen=True)
class Settings:
    postgres_dsn: str
    activity_db_path: str
    max_rows: int
    query_timeout_ms: int


def load_settings() -> Settings:
    dsn = os.environ.get("DATAREGENT_POSTGRES_DSN", "").strip()
    if not dsn:
        raise RuntimeError(
            "Set DATAREGENT_POSTGRES_DSN to a connection string for a read-only database user, "
            "for example postgresql://reader:secret@localhost:5432/mydb"
        )
    return Settings(
        postgres_dsn=dsn,
        activity_db_path=os.environ.get("DATAREGENT_ACTIVITY_DB", "dataregent_activity.db"),
        max_rows=_positive_int("DATAREGENT_MAX_ROWS", _DEFAULT_MAX_ROWS),
        query_timeout_ms=_positive_int(
            "DATAREGENT_QUERY_TIMEOUT_MS",
            _DEFAULT_QUERY_TIMEOUT_MS,
        ),
    )


def _positive_int(name: str, default: int) -> int:
    raw = os.environ.get(name)
    if raw is None or raw.strip() == "":
        return default
    value = int(raw)
    if value < 1:
        raise ValueError(f"{name} must be a positive integer, got {raw!r}.")
    return value
