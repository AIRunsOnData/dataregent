"""Query policy: only a single read-only SELECT is accepted.

The policy parses the statement with sqlparse instead of matching regexes, so keywords inside
string literals or comments do not cause false alarms and cannot hide a write. Connectors also
open read-only sessions, so the database stays protected if a statement slips through.
"""

from __future__ import annotations

import sqlparse
from sqlparse import tokens as T
from sqlparse.sql import Statement

# Statement types that only read.
_ALLOWED_TYPES = frozenset({"SELECT"})

# Keywords that write, change schema, change permissions, or take locks (SHARE and UPDATE
# also catch FOR SHARE / FOR UPDATE row locks).
# Checked on every token, so they are caught inside CTEs and subqueries as well.
_FORBIDDEN_KEYWORDS = frozenset(
    {
        "INSERT",
        "UPDATE",
        "DELETE",
        "MERGE",
        "UPSERT",
        "SHARE",
        "CREATE",
        "ALTER",
        "DROP",
        "TRUNCATE",
        "RENAME",
        "COMMENT",
        "GRANT",
        "REVOKE",
        "COPY",
        "CALL",
        "DO",
        "EXECUTE",
        "PREPARE",
        "LOCK",
        "VACUUM",
        "ANALYZE",
        "CLUSTER",
        "REINDEX",
        "REFRESH",
        "SET",
        "RESET",
        "LISTEN",
        "NOTIFY",
        "UNLISTEN",
        "DISCARD",
        "BEGIN",
        "COMMIT",
        "ROLLBACK",
        "SAVEPOINT",
        "INTO",
    }
)

# Functions that change state, reach outside the database, or stall it.
_FORBIDDEN_FUNCTIONS = frozenset(
    {
        "pg_sleep",
        "pg_sleep_for",
        "pg_sleep_until",
        "pg_terminate_backend",
        "pg_cancel_backend",
        "pg_reload_conf",
        "pg_read_file",
        "pg_read_binary_file",
        "pg_ls_dir",
        "pg_stat_file",
        "lo_import",
        "lo_export",
        "lo_unlink",
        "set_config",
        "nextval",
        "setval",
        "dblink",
        "dblink_exec",
        "query_to_xml",
        "pg_advisory_lock",
        "pg_advisory_xact_lock",
    }
)


class PolicyViolation(ValueError):
    """The SQL is not a single read-only SELECT."""


def validate_select(sql: str) -> str:
    """Return the statement without its trailing semicolon, or raise PolicyViolation."""
    if not sql or not sql.strip():
        raise PolicyViolation("Empty query.")

    statements = [s for s in sqlparse.parse(sql) if s.value.strip(" \t\r\n;")]
    if len(statements) != 1:
        raise PolicyViolation(f"Exactly one statement is allowed; found {len(statements)}.")
    statement = statements[0]

    statement_type = statement.get_type()
    if statement_type not in _ALLOWED_TYPES:
        raise PolicyViolation(
            f"Only SELECT queries are allowed; this is {statement_type or 'not recognised'}."
        )

    _check_tokens(statement)
    return str(statement).strip().rstrip(";").strip()


def _check_tokens(statement: Statement) -> None:
    previous_name = ""
    for token in statement.flatten():
        if token.is_whitespace or token.ttype in T.Comment:
            continue
        value = token.value.upper()
        if token.ttype in T.Keyword or token.ttype in T.Keyword.DML or token.ttype in T.Keyword.DDL:
            if value in _FORBIDDEN_KEYWORDS:
                raise PolicyViolation(f"Keyword {value} is not allowed in read-only queries.")
        if token.ttype in T.Name or token.ttype in T.Keyword:
            previous_name = token.value.lower()
            continue
        if token.ttype in T.Punctuation and token.value == "(":
            if previous_name.split(".")[-1].strip('"') in _FORBIDDEN_FUNCTIONS:
                raise PolicyViolation(f"Function {previous_name} is not allowed.")
        previous_name = ""


def limit_rows(sql: str, max_rows: int) -> str:
    """Cap the result size.

    Asks for one row more than the cap so the caller can tell the agent the result was cut.
    """
    if max_rows < 1:
        raise ValueError("max_rows must be at least 1.")
    return f"SELECT * FROM (\n{sql}\n) AS dr_rows LIMIT {max_rows + 1}"
