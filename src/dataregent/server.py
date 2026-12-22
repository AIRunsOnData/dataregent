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
    "DataRegent gives read-only access to data. Use show_sources to see the configured sources, "
    "discover to find datasets and fields by keyword, show_datasets and show_schema to browse, "
    "then read_data with one SELECT statement. When there is more than one source, pass source. "
    "Anything that would change data is blocked. Large results are cut; if truncated is true, "
    "filter or aggregate."
)

# Lets MCP clients know these tools never change data.
_READ_ONLY = ToolAnnotations(read_only_hint=True, destructive_hint=False, idempotent_hint=True)


class UnknownSource(ValueError):
    """The agent asked for a source that is not configured, or did not say which one."""


def build_server(settings: Settings) -> MCPServer:
    connectors = {
        name: PostgresConnector(
            dsn=source.dsn,
            query_timeout_ms=settings.query_timeout_ms,
            max_rows=settings.max_rows,
        )
        for name, source in settings.sources.items()
    }
    activity = ActivityLog(settings.activity_db_path)
    mcp = MCPServer(
        "DataRegent",
        instructions=_INSTRUCTIONS,
        website_url="https://airunsondata.com",
        version=__version__,
    )

    def _connector(source: str | None) -> PostgresConnector:
        if source is None:
            if len(connectors) == 1:
                return next(iter(connectors.values()))
            raise UnknownSource(
                f"Several sources are configured; pass source as one of: {', '.join(connectors)}."
            )
        try:
            return connectors[source]
        except KeyError:
            raise UnknownSource(
                f"Unknown source {source!r}; configured: {', '.join(connectors)}."
            ) from None

    async def _run(
        operation: str,
        inputs: dict[str, Any],
        call: Callable[[], QueryResult],
    ) -> dict[str, Any]:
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
    async def show_sources() -> dict[str, Any]:
        """List the configured data sources and their types."""
        rows: list[list[object]] = [[s.name, s.type] for s in settings.sources.values()]
        return await _run(
            "show_sources",
            {},
            lambda: QueryResult(columns=["source", "type"], rows=rows, truncated=False),
        )

    @mcp.tool(annotations=_READ_ONLY)
    async def discover(text: str, source: str | None = None) -> dict[str, Any]:
        """Find datasets and fields whose names or descriptions mention the text."""
        return await _run(
            "discover",
            {"text": text, "source": source},
            lambda: _connector(source).discover(text),
        )

    @mcp.tool(annotations=_READ_ONLY)
    async def show_datasets(
        namespace: str | None = None,
        source: str | None = None,
    ) -> dict[str, Any]:
        """List the datasets (tables and views) available, optionally in one namespace."""
        return await _run(
            "show_datasets",
            {"namespace": namespace, "source": source},
            lambda: _connector(source).datasets(namespace),
        )

    @mcp.tool(annotations=_READ_ONLY)
    async def show_schema(
        dataset: str,
        namespace: str = "public",
        source: str | None = None,
    ) -> dict[str, Any]:
        """Show a dataset's fields with their types."""
        return await _run(
            "show_schema",
            {"dataset": dataset, "namespace": namespace, "source": source},
            lambda: _connector(source).schema_of(dataset, namespace),
        )

    @mcp.tool(annotations=_READ_ONLY)
    async def read_data(statement: str, source: str | None = None) -> dict[str, Any]:
        """Run one SELECT statement and return the rows (cut at the limit, see truncated)."""
        return await _run(
            "read_data",
            {"statement": statement, "source": source},
            lambda: _connector(source).read(statement),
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
