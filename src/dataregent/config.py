"""Settings: a YAML file with one or more data sources, or a single DSN from the environment.

Secrets never live in the file: a value like ${SALES_DB_DSN} is read from the environment.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path

import yaml

_DEFAULT_MAX_ROWS = 1000
# Long enough for an analytical query, short enough that a runaway scan does not hold the
# database for minutes.
_DEFAULT_QUERY_TIMEOUT_MS = 30_000
_DEFAULT_CONFIG_FILE = "dataregent.yaml"
_SUPPORTED_TYPES = frozenset({"postgres"})
_ENV_REF = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}")
_SOURCE_NAME = re.compile(r"^[a-z][a-z0-9_]{0,62}$")


class ConfigError(RuntimeError):
    """The configuration is missing or invalid."""


@dataclass(frozen=True)
class Source:
    name: str
    type: str
    dsn: str


@dataclass(frozen=True)
class Settings:
    sources: dict[str, Source]
    activity_db_path: str
    max_rows: int
    query_timeout_ms: int


def load_settings() -> Settings:
    """Read DATAREGENT_CONFIG (or ./dataregent.yaml), else fall back to DATAREGENT_POSTGRES_DSN."""
    config_path = os.environ.get("DATAREGENT_CONFIG", "").strip()
    if config_path:
        return load_file(Path(config_path))
    if Path(_DEFAULT_CONFIG_FILE).is_file():
        return load_file(Path(_DEFAULT_CONFIG_FILE))

    dsn = os.environ.get("DATAREGENT_POSTGRES_DSN", "").strip()
    if not dsn:
        raise ConfigError(
            "No data source configured. Create dataregent.yaml (or point DATAREGENT_CONFIG at "
            "one), or set DATAREGENT_POSTGRES_DSN to a connection string for a read-only user."
        )
    return Settings(
        sources={"default": Source(name="default", type="postgres", dsn=dsn)},
        activity_db_path=os.environ.get("DATAREGENT_ACTIVITY_DB", "dataregent_activity.db"),
        max_rows=_positive_int_env("DATAREGENT_MAX_ROWS", _DEFAULT_MAX_ROWS),
        query_timeout_ms=_positive_int_env(
            "DATAREGENT_QUERY_TIMEOUT_MS", _DEFAULT_QUERY_TIMEOUT_MS
        ),
    )


def load_file(path: Path) -> Settings:
    if not path.is_file():
        raise ConfigError(f"Config file {path} not found.")
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    if not isinstance(raw, dict):
        raise ConfigError(f"{path}: top level must be a mapping.")

    sources_raw = raw.get("sources")
    if not isinstance(sources_raw, dict) or not sources_raw:
        raise ConfigError(f"{path}: 'sources' must list at least one data source.")
    sources = {name: _parse_source(path, name, spec) for name, spec in sources_raw.items()}

    limits = raw.get("limits") or {}
    if not isinstance(limits, dict):
        raise ConfigError(f"{path}: 'limits' must be a mapping.")
    return Settings(
        sources=sources,
        activity_db_path=str(raw.get("activity_db", "dataregent_activity.db")),
        max_rows=_positive_int("limits.max_rows", limits.get("max_rows", _DEFAULT_MAX_ROWS)),
        query_timeout_ms=_positive_int(
            "limits.query_timeout_ms", limits.get("query_timeout_ms", _DEFAULT_QUERY_TIMEOUT_MS)
        ),
    )


def _parse_source(path: Path, name: object, spec: object) -> Source:
    if not isinstance(name, str) or not _SOURCE_NAME.match(name):
        raise ConfigError(
            f"{path}: source name {name!r} must be lowercase letters, digits or underscores."
        )
    if not isinstance(spec, dict):
        raise ConfigError(f"{path}: source {name!r} must be a mapping.")
    source_type = spec.get("type")
    if source_type not in _SUPPORTED_TYPES:
        raise ConfigError(
            f"{path}: source {name!r} has type {source_type!r}; "
            f"supported: {', '.join(sorted(_SUPPORTED_TYPES))}."
        )
    dsn = spec.get("dsn")
    if not isinstance(dsn, str) or not dsn.strip():
        raise ConfigError(f"{path}: source {name!r} needs a 'dsn'.")
    return Source(name=name, type=source_type, dsn=_expand_env(path, name, dsn))


def _expand_env(path: Path, name: str, value: str) -> str:
    def replace(match: re.Match[str]) -> str:
        var = match.group(1)
        resolved = os.environ.get(var)
        if not resolved:
            raise ConfigError(f"{path}: source {name!r} uses ${{{var}}}, which is not set.")
        return resolved

    return _ENV_REF.sub(replace, value)


def _positive_int_env(name: str, default: int) -> int:
    raw = os.environ.get(name)
    if raw is None or raw.strip() == "":
        return default
    return _positive_int(name, raw)


def _positive_int(name: str, raw: object) -> int:
    try:
        value = int(raw)  # type: ignore[arg-type]
    except (TypeError, ValueError) as exc:
        raise ConfigError(f"{name} must be a positive integer, got {raw!r}.") from exc
    if value < 1:
        raise ConfigError(f"{name} must be a positive integer, got {raw!r}.")
    return value
