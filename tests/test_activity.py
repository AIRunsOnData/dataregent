from __future__ import annotations

from pathlib import Path

from dataregent.activity import Activity, ActivityLog


def test_records_are_stored_newest_first(tmp_path: Path) -> None:
    log = ActivityLog(tmp_path / "activity.db")
    log.record(Activity("show_datasets", {"namespace": None}, "ok", 5, row_count=3))
    log.record(Activity("read_data", {"statement": "DROP TABLE x"}, "blocked", 1, message="no"))

    rows = log.recent()

    assert [row["operation"] for row in rows] == ["read_data", "show_datasets"]
    assert rows[0]["outcome"] == "blocked"
    assert rows[1]["row_count"] == 3


def test_a_broken_activity_store_never_raises(tmp_path: Path) -> None:
    # A directory cannot be opened as a SQLite file, so every write fails.
    log = ActivityLog(tmp_path)
    log.record(Activity("show_datasets", {}, "ok", 1))
