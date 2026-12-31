"""A tiny warehouse and guide folder, so tests need neither hecks.duckdb nor an API key."""

from collections.abc import Iterator
from pathlib import Path

import duckdb
import pytest

from framework import database


@pytest.fixture
def warehouse(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    """Point the framework at a small shop database."""
    path = tmp_path / "warehouse.duckdb"
    conn = duckdb.connect(str(path))
    conn.execute("""
        CREATE SCHEMA shop;
        CREATE TABLE shop.customers (customer_id INTEGER, full_name VARCHAR, country VARCHAR);
        INSERT INTO shop.customers VALUES
            (1, 'Ada', 'UK'), (2, 'Grace', 'US'), (3, 'Linus', 'FI'), (4, 'Idle', NULL);
        CREATE TABLE shop.orders (
            order_id INTEGER, customer_id INTEGER, amount DOUBLE, status VARCHAR);
        INSERT INTO shop.orders VALUES
            (1, 1, 100, 'Shipped'), (2, 1, 50, 'Cancelled'), (3, 2, 10, 'Shipped'),
            (4, 2, 10.5, 'Shipped'), (5, 3, 0.01, 'Shipped');
    """)
    conn.close()
    monkeypatch.setattr(database, "DATABASE_PATH", path)
    yield path
