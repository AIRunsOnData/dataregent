"""Server-level tests that need no database: guards reject before any connection is made."""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest
from mcp.server.mcpserver.exceptions import ToolError

from dataregent.activity import ActivityLog
from dataregent.config import Settings
from dataregent.server import build_server


def _settings(tmp_path: Path) -> Settings:
    return Settings(
        postgres_dsn="postgresql://reader@localhost:1/none",
        activity_db_path=str(tmp_path / "activity.db"),
        max_rows=10,
        query_timeout_ms=1000,
    )


def test_every_tool_is_marked_read_only(tmp_path: Path) -> None:
    server = build_server(_settings(tmp_path))
    tools = asyncio.run(server.list_tools())
    assert {tool.name for tool in tools} == {"show_datasets", "show_schema", "read_data"}
    assert all(tool.annotations.read_only_hint for tool in tools)


def test_a_write_is_blocked_with_a_reason_and_logged(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    server = build_server(settings)

    with pytest.raises(ToolError, match=r"Blocked: Only SELECT"):
        asyncio.run(server.call_tool("read_data", {"statement": "DROP TABLE orders"}))

    [entry] = ActivityLog(settings.activity_db_path).recent()
    assert entry["operation"] == "read_data"
    assert entry["outcome"] == "blocked"
