from __future__ import annotations

from pathlib import Path

import pytest

from dataregent.config import ConfigError, load_file, load_settings


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    # Run in an empty folder so a real dataregent.yaml is never picked up.
    monkeypatch.chdir(tmp_path)
    for var in ("DATAREGENT_CONFIG", "DATAREGENT_POSTGRES_DSN", "DATAREGENT_MAX_ROWS"):
        monkeypatch.delenv(var, raising=False)


def _write(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "dataregent.yaml"
    path.write_text(text, encoding="utf-8")
    return path


def test_requires_some_source() -> None:
    with pytest.raises(ConfigError):
        load_settings()


def test_single_dsn_from_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATAREGENT_POSTGRES_DSN", "postgresql://reader@localhost/db")
    monkeypatch.setenv("DATAREGENT_MAX_ROWS", "50")
    settings = load_settings()
    assert list(settings.sources) == ["default"]
    assert settings.max_rows == 50
    assert settings.query_timeout_ms == 30_000


def test_rejects_a_zero_limit(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATAREGENT_POSTGRES_DSN", "postgresql://reader@localhost/db")
    monkeypatch.setenv("DATAREGENT_MAX_ROWS", "0")
    with pytest.raises(ConfigError):
        load_settings()


def test_file_with_two_sources_and_env_secrets(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("SALES_DSN", "postgresql://reader:s3cret@db1/sales")
    _write(
        tmp_path,
        """
sources:
  sales:
    type: postgres
    dsn: ${SALES_DSN}
  ops:
    type: postgres
    dsn: postgresql://reader@db2/ops
limits:
  max_rows: 200
""",
    )
    settings = load_settings()  # picks up ./dataregent.yaml
    assert list(settings.sources) == ["sales", "ops"]
    assert settings.sources["sales"].dsn == "postgresql://reader:s3cret@db1/sales"
    assert settings.max_rows == 200


def test_config_env_var_points_at_file(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    other = tmp_path / "other.yaml"
    other.write_text("sources:\n  a:\n    type: postgres\n    dsn: postgresql://x/a\n")
    monkeypatch.setenv("DATAREGENT_CONFIG", str(other))
    assert list(load_settings().sources) == ["a"]


@pytest.mark.parametrize(
    "text",
    [
        "sources: {}",
        "sources:\n  sales:\n    type: mysql\n    dsn: x",
        "sources:\n  Sales:\n    type: postgres\n    dsn: x",
        "sources:\n  sales:\n    type: postgres",
        "sources:\n  sales:\n    type: postgres\n    dsn: ${NOT_SET_ANYWHERE}",
        "sources:\n  sales:\n    type: postgres\n    dsn: x\nlimits:\n  max_rows: -1",
    ],
)
def test_invalid_files_are_rejected(tmp_path: Path, text: str) -> None:
    with pytest.raises(ConfigError):
        load_file(_write(tmp_path, text))
