from __future__ import annotations

import pytest

from dataregent.config import load_settings


def test_requires_a_dsn(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("DATAREGENT_POSTGRES_DSN", raising=False)
    with pytest.raises(RuntimeError):
        load_settings()


def test_reads_limits_from_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATAREGENT_POSTGRES_DSN", "postgresql://reader@localhost/db")
    monkeypatch.setenv("DATAREGENT_MAX_ROWS", "50")
    settings = load_settings()
    assert settings.max_rows == 50
    assert settings.query_timeout_ms == 30_000


def test_rejects_a_zero_limit(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATAREGENT_POSTGRES_DSN", "postgresql://reader@localhost/db")
    monkeypatch.setenv("DATAREGENT_MAX_ROWS", "0")
    with pytest.raises(ValueError):
        load_settings()
