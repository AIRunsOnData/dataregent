"""Activity log: one row per request, stored in SQLite.

Recording must never break the call it records, so every failure here is logged and swallowed.
"""

from __future__ import annotations

import json
import logging
import sqlite3
import threading
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

logger = logging.getLogger(__name__)

# language=SQLite
_CREATE_TABLE = """
CREATE TABLE IF NOT EXISTS activity (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    ts          TEXT    NOT NULL,
    operation   TEXT    NOT NULL,
    inputs      TEXT    NOT NULL,
    outcome     TEXT    NOT NULL,
    row_count   INTEGER,
    duration_ms INTEGER NOT NULL,
    message     TEXT
)
"""

# language=SQLite
_INSERT = """
INSERT INTO activity (ts, operation, inputs, outcome, row_count, duration_ms, message)
VALUES (?, ?, ?, ?, ?, ?, ?)
"""


@dataclass(frozen=True)
class Activity:
    operation: str
    inputs: dict[str, object]
    outcome: str  # "ok", "rejected" (blocked by a guard) or "error" (backend failure)
    duration_ms: int
    row_count: int | None = None
    message: str | None = None


class ActivityLog:
    """Append-only activity log in a local SQLite file."""

    def __init__(self, path: str | Path) -> None:
        self._path = str(path)
        self._lock = threading.Lock()
        try:
            with self._connect() as conn:
                conn.execute(_CREATE_TABLE)
        except sqlite3.Error:
            logger.exception("Could not initialise the activity log at %s", self._path)

    def record(self, entry: Activity) -> None:
        try:
            with self._lock, self._connect() as conn:
                conn.execute(
                    _INSERT,
                    (
                        datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
                        entry.operation,
                        json.dumps(entry.inputs, default=str, sort_keys=True),
                        entry.outcome,
                        entry.row_count,
                        entry.duration_ms,
                        entry.message,
                    ),
                )
        except sqlite3.Error:
            logger.exception("Could not write activity for %s", entry.operation)

    def recent(self, limit: int = 50) -> list[dict[str, object]]:
        """Return the most recent records, newest first."""
        with self._connect() as conn:
            conn.row_factory = sqlite3.Row
            rows = conn.execute(
                "SELECT * FROM activity ORDER BY id DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [dict(row) for row in rows]

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self._path, timeout=5)
