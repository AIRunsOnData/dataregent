"""MCP server: read-only data tools for AI agents."""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Callable
from typing import Any

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations

from dataregent import __version__
from dataregent.activity import Activity, ActivityLog
from dataregent.config import Settings
from dataregent.connectors.postgres import PostgresConnector, QueryResult
from dataregent.policy import PolicyViolation

logger = logging.getLogger(__name__)

_INSTRUCTIONS = (
    "DataRegent gives read-only access to data. Use show_datasets to see what exists, "
    "show_schema to see a dataset's fields, then read_data with one SELECT statement. "
    "Anything that would change data is blocked. Large results are cut; if truncated is true, "
    "filter or aggregate."
)


# Lets MCP clients know these tools never change data.
_READ_ONLY = ToolAnnotations(read_only_hint=True, destructive_hint=False, idempotent_hint=True)


def build_server(settings: Settings) -> MCPServer:
    connector = PostgresConnector(
        dsn=settings.postgres_dsn,
        query_timeout_ms=settings.query_timeout_ms,
        max_rows=settings.max_rows,
    )
    activity = ActivityLog(settings.activity_db_path)
    mcp = MCPServer(
        "DataRegent",
        instructions=_INSTRUCTIONS,
        website_url="https://airunsondata.com",
        version=__version__,
    )

    async def _run(operation: str, inputs: dict[str, Any], call: Callable[[], QueryResult]):
        started = time.monotonic()
        try:
            result = await asyncio.to_thread(call)
        except (PolicyViolation, ValueError) as exc:
            _log(activity, operation, inputs, "blocked", started, message=str(exc))
            raise ToolError(f"Blocked: {exc}") from exc
        except Exception as exc:
            _log(activity, operation, inputs, "error", started, message=str(exc))
            logger.exception("%s failed", operation)
            # The agent needs the database's message (unknown column, bad syntax) to fix its query.
            raise ToolError(f"Database error: {exc}") from exc
        _log(activity, operation, inputs, "ok", started, row_count=len(result.rows))
        return _to_payload(result)

    @mcp.tool(annotations=_READ_ONLY)
    async def show_datasets(namespace: str | None = None) -> dict[str, Any]:
        """List the datasets (tables and views) available, optionally in one namespace."""
        return await _run(
            "show_datasets",
            {"namespace": namespace},
            lambda: connector.datasets(namespace),
        )

    @mcp.tool(annotations=_READ_ONLY)
    async def show_schema(dataset: str, namespace: str = "public") -> dict[str, Any]:
        """Show a dataset's fields with their types."""
        return await _run(
            "show_schema",
            {"dataset": dataset, "namespace": namespace},
            lambda: connector.schema_of(dataset, namespace),
        )

    @mcp.tool(annotations=_READ_ONLY)
    async def read_data(statement: str) -> dict[str, Any]:
        """Run one SELECT statement and return the rows (cut at the limit, see truncated)."""
        return await _run(
            "read_data",
            {"statement": statement},
            lambda: connector.read(statement),
        )

    return mcp


def _log(
    activity: ActivityLog,
    operation: str,
    inputs: dict[str, Any],
    outcome: str,
    started: float,
    row_count: int | None = None,
    message: str | None = None,
) -> None:
    activity.record(
        Activity(
            operation=operation,
            inputs=inputs,
            outcome=outcome,
            duration_ms=int((time.monotonic() - started) * 1000),
            row_count=row_count,
            message=message,
        )
    )


def _to_payload(result: QueryResult) -> dict[str, Any]:
    return {
        "columns": result.columns,
        "rows": [[_jsonable(value) for value in row] for row in result.rows],
        "row_count": len(result.rows),
        "truncated": result.truncated,
    }


def _jsonable(value: object) -> object:
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    return str(value)
