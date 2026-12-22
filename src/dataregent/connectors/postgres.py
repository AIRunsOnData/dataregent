"""PostgreSQL connector.

Statements go through the query policy, and every session is opened read-only with a timeout.
"""

from __future__ import annotations

from dataclasses import dataclass

import psycopg
from psycopg import sql as pgsql

from dataregent.policy import limit_rows, validate_select

# language=PostgreSQL
_LIST_TABLES = """
SELECT table_schema, table_name, table_type
FROM information_schema.tables
WHERE table_schema NOT IN ('pg_catalog', 'information_schema')
  AND (%(schema)s::text IS NULL OR table_schema = %(schema)s::text)
ORDER BY table_schema, table_name
"""

# language=PostgreSQL
_DESCRIBE_TABLE = """
SELECT column_name, data_type, is_nullable, column_default
FROM information_schema.columns
WHERE table_schema = %(schema)s AND table_name = %(table)s
ORDER BY ordinal_position
"""


# Matches dataset names, field names and their comments, so agents can find data by meaning.
# language=PostgreSQL
_DISCOVER = """
WITH fields AS (
    SELECT c.table_schema,
           c.table_name,
           c.column_name,
           c.data_type,
           c.ordinal_position,
           col_description(cls.oid, c.ordinal_position::int) AS field_note,
           obj_description(cls.oid, 'pg_class') AS dataset_note
    FROM information_schema.columns c
    JOIN pg_catalog.pg_namespace ns ON ns.nspname = c.table_schema
    JOIN pg_catalog.pg_class cls ON cls.relname = c.table_name AND cls.relnamespace = ns.oid
    WHERE c.table_schema NOT IN ('pg_catalog', 'information_schema')
)
SELECT table_schema, table_name, column_name, data_type, field_note, dataset_note
FROM fields
WHERE table_name ILIKE %(pattern)s
   OR column_name ILIKE %(pattern)s
   OR field_note ILIKE %(pattern)s
   OR dataset_note ILIKE %(pattern)s
ORDER BY table_schema, table_name, ordinal_position
LIMIT %(limit)s
"""

_DISCOVER_LIMIT = 200


@dataclass(frozen=True)
class QueryResult:
    columns: list[str]
    rows: list[list[object]]
    truncated: bool


class PostgresConnector:
    def __init__(self, dsn: str, query_timeout_ms: int, max_rows: int) -> None:
        self._dsn = dsn
        self._query_timeout_ms = query_timeout_ms
        self._max_rows = max_rows

    def read(self, statement: str) -> QueryResult:
        """Run one read-only SELECT and return at most max_rows rows."""
        checked = validate_select(statement)
        columns, rows = self._fetch(limit_rows(checked, self._max_rows), None)
        truncated = len(rows) > self._max_rows
        return QueryResult(columns=columns, rows=rows[: self._max_rows], truncated=truncated)

    def datasets(self, schema: str | None = None) -> QueryResult:
        columns, rows = self._fetch(_LIST_TABLES, {"schema": schema})
        return QueryResult(columns=columns, rows=rows, truncated=False)

    def schema_of(self, table: str, schema: str = "public") -> QueryResult:
        columns, rows = self._fetch(_DESCRIBE_TABLE, {"schema": schema, "table": table})
        if not rows:
            raise ValueError(f"Table {schema}.{table} was not found.")
        return QueryResult(columns=columns, rows=rows, truncated=False)

    def discover(self, text: str) -> QueryResult:
        """Find datasets and fields whose names or comments contain the text."""
        cleaned = text.strip()
        if not cleaned:
            raise ValueError("Give a word or phrase to search for.")
        # Treat the text literally: escape LIKE wildcards before wrapping it in %...%.
        escaped = cleaned.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        columns, rows = self._fetch(
            _DISCOVER, {"pattern": f"%{escaped}%", "limit": _DISCOVER_LIMIT + 1}
        )
        truncated = len(rows) > _DISCOVER_LIMIT
        return QueryResult(columns=columns, rows=rows[:_DISCOVER_LIMIT], truncated=truncated)

    def _fetch(
        self,
        query: str,
        params: dict[str, object] | None,
    ) -> tuple[list[str], list[list[object]]]:
        with psycopg.connect(self._dsn, autocommit=False) as conn:
            conn.read_only = True
            with conn.cursor() as cur:
                cur.execute(
                    pgsql.SQL("SET LOCAL statement_timeout = {}").format(
                        pgsql.Literal(self._query_timeout_ms)
                    )
                )
                cur.execute(query, params)
                columns = [col.name for col in cur.description or []]
                rows = [list(row) for row in cur.fetchall()]
            conn.rollback()
        return columns, rows
