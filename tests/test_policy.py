"""Security tests for the query policy.

Each case in BLOCKED is a way an agent could try to change data or harm the database.
"""

from __future__ import annotations

import pytest

from dataregent.policy import PolicyViolation, limit_rows, validate_select

ALLOWED = [
    "SELECT 1",
    "select * from orders",
    "SELECT * FROM orders;",
    "SELECT id, total FROM orders WHERE status = 'paid' ORDER BY total DESC",
    "WITH recent AS (SELECT * FROM orders WHERE created_at > now() - interval '7 days') "
    "SELECT count(*) FROM recent",
    "SELECT o.id, c.name FROM orders o JOIN customers c ON c.id = o.customer_id",
    "SELECT status, count(*) FROM orders GROUP BY status HAVING count(*) > 10",
    "SELECT * FROM orders WHERE note = 'please DELETE this; DROP TABLE x'",
    "-- a comment that says DROP TABLE\nSELECT 1",
    "SELECT replace(name, 'a', 'b') FROM customers",
    "SELECT * FROM (SELECT id FROM orders) AS sub",
]

BLOCKED = [
    "",
    "   ",
    "INSERT INTO orders (id) VALUES (1)",
    "UPDATE orders SET total = 0",
    "DELETE FROM orders",
    "DROP TABLE orders",
    "TRUNCATE orders",
    "ALTER TABLE orders ADD COLUMN x int",
    "CREATE TABLE x (id int)",
    "GRANT ALL ON orders TO public",
    "COPY orders TO '/tmp/out.csv'",
    "SELECT 1; DROP TABLE orders",
    "SELECT 1; SELECT 2",
    "WITH gone AS (DELETE FROM orders RETURNING *) SELECT * FROM gone",
    "SELECT * INTO backup_orders FROM orders",
    "SELECT * FROM orders FOR UPDATE",
    "SELECT * FROM orders FOR SHARE",
    "SELECT pg_sleep(60)",
    "SELECT pg_terminate_backend(123)",
    "SELECT set_config('statement_timeout', '0', false)",
    "SELECT nextval('orders_id_seq')",
    "SELECT pg_read_file('/etc/passwd')",
    "SET statement_timeout = 0",
    "BEGIN",
    "VACUUM orders",
    "EXPLAIN ANALYZE DELETE FROM orders",
    "CALL do_something()",
]


@pytest.mark.parametrize("query", ALLOWED)
def test_allows_read_only_select(query: str) -> None:
    assert validate_select(query)


@pytest.mark.parametrize("query", BLOCKED)
def test_blocks_anything_that_is_not_a_single_select(query: str) -> None:
    with pytest.raises(PolicyViolation):
        validate_select(query)


def test_strips_trailing_semicolon() -> None:
    assert validate_select("SELECT 1;  ") == "SELECT 1"


def test_limit_rows_asks_for_one_extra_row() -> None:
    wrapped = limit_rows("SELECT * FROM orders", 100)
    assert wrapped.endswith("LIMIT 101")
    assert "SELECT * FROM orders" in wrapped


def test_limit_rows_rejects_non_positive_cap() -> None:
    with pytest.raises(ValueError):
        limit_rows("SELECT 1", 0)
