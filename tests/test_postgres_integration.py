"""Integration tests against a real PostgreSQL.

They run only when DATAREGENT_TEST_POSTGRES_DSN is set (CI starts a Postgres service), so the
unit suite still runs on a laptop without a database.
"""

from __future__ import annotations

import os

import pytest

psycopg = pytest.importorskip("psycopg")

from dataregent.connectors.postgres import PostgresConnector  # noqa: E402
from dataregent.policy import PolicyViolation  # noqa: E402

DSN = os.environ.get("DATAREGENT_TEST_POSTGRES_DSN")

pytestmark = pytest.mark.skipif(not DSN, reason="DATAREGENT_TEST_POSTGRES_DSN is not set")


@pytest.fixture(scope="module", autouse=True)
def orders_table() -> None:
    # Set up with a normal (writable) connection; the connector under test never gets one.
    with psycopg.connect(DSN, autocommit=True) as conn:
        conn.execute("DROP TABLE IF EXISTS public.orders")
        conn.execute("CREATE TABLE public.orders (id int PRIMARY KEY, amount numeric NOT NULL)")
        conn.execute("INSERT INTO public.orders SELECT g, g * 10 FROM generate_series(1, 5) g")
        conn.execute("COMMENT ON TABLE public.orders IS 'Customer purchases'")
        conn.execute("COMMENT ON COLUMN public.orders.amount IS 'Order value in GBP'")


def _connector(max_rows: int = 1000, timeout_ms: int = 5000) -> PostgresConnector:
    return PostgresConnector(DSN, query_timeout_ms=timeout_ms, max_rows=max_rows)


def test_select_returns_rows() -> None:
    result = _connector().read("SELECT id, amount FROM orders ORDER BY id")
    assert result.columns == ["id", "amount"]
    assert [row[0] for row in result.rows] == [1, 2, 3, 4, 5]
    assert result.truncated is False


def test_row_limit_sets_truncated() -> None:
    result = _connector(max_rows=2).read("SELECT id FROM orders ORDER BY id")
    assert [row[0] for row in result.rows] == [1, 2]
    assert result.truncated is True


def test_policy_blocks_write_before_database() -> None:
    with pytest.raises(PolicyViolation):
        _connector().read("DELETE FROM orders")


def test_database_refuses_write_even_if_policy_is_bypassed() -> None:
    # The read-only session must stop a write that skipped the policy.
    with pytest.raises(psycopg.errors.ReadOnlySqlTransaction):
        _connector()._fetch("INSERT INTO orders VALUES (99, 1)", None)
    with psycopg.connect(DSN) as conn:
        assert conn.execute("SELECT count(*) FROM orders").fetchone()[0] == 5


def test_statement_timeout_applies() -> None:
    # pg_sleep is blocked by the policy, so call the transport directly to prove the timeout.
    with pytest.raises(psycopg.errors.QueryCanceled):
        _connector(timeout_ms=100)._fetch("SELECT pg_sleep(2)", None)


def test_datasets_finds_orders() -> None:
    result = _connector().datasets(schema="public")
    assert ["public", "orders", "BASE TABLE"] in result.rows


def test_schema_of_lists_columns() -> None:
    result = _connector().schema_of("orders")
    assert [row[0] for row in result.rows] == ["id", "amount"]


def test_schema_of_missing_dataset_raises() -> None:
    with pytest.raises(ValueError, match="was not found"):
        _connector().schema_of("no_such_table")


def test_discover_matches_names_and_descriptions() -> None:
    by_name = _connector().discover("amount")
    assert ["public", "orders", "amount"] == by_name.rows[0][:3]
    by_note = _connector().discover("gbp")
    assert by_note.rows[0][4] == "Order value in GBP"
    by_dataset_note = _connector().discover("purchases")
    assert {row[2] for row in by_dataset_note.rows} == {"id", "amount"}


def test_discover_treats_wildcards_literally() -> None:
    assert _connector().discover("%").rows == []
