"""Safety and error handling of the query layer."""

from pathlib import Path

import duckdb
import pytest

from framework import database


def test_queries_cannot_read_local_files(warehouse: Path, tmp_path: Path) -> None:
    secret = tmp_path / "secret.env"
    secret.write_text("KEY=hunter2")
    result = database.execute_query(f"SELECT content FROM read_text('{secret.as_posix()}')")
    assert not result.is_success
    assert "hunter2" not in str(result.error_message)


def test_queries_cannot_write_local_files(warehouse: Path, tmp_path: Path) -> None:
    target = tmp_path / "leak.csv"
    result = database.execute_query(f"COPY (SELECT 1) TO '{target.as_posix()}'")
    assert not result.is_success
    assert not target.exists()


def test_queries_cannot_reopen_the_sandbox(warehouse: Path) -> None:
    assert not database.execute_query("SET enable_external_access = true").is_success


def test_normal_queries_still_work(warehouse: Path) -> None:
    result = database.execute_query("SELECT COUNT(*) AS n FROM shop.orders")
    assert result.dataframe is not None
    assert result.dataframe.item() == 5


def test_schema_helpers(warehouse: Path) -> None:
    assert database.list_schemas() == ["shop"]
    assert database.list_tables("shop") == ["customers", "orders"]
    assert database.list_tables("nope") is None
    assert database.describe_table("shop", "orders")[0] == "order_id (INTEGER, nullable)"


def test_schema_helpers_report_a_missing_database(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(database, "DATABASE_PATH", tmp_path / "missing.duckdb")
    with pytest.raises(duckdb.Error):
        database.list_schemas()


@pytest.mark.parametrize(
    "query", ["", "SELECT 'unclosed", "SELECT 1; SELECT 2", "DROP TABLE shop.orders", "SELECT ("]
)
def test_validate_rejects_anything_but_one_select(query: str) -> None:
    result = database.validate_query(query)
    assert not result.is_valid
    assert result.error_message


@pytest.mark.parametrize(
    "query", ["SELECT 1;", "WITH a AS (SELECT 1) SELECT * FROM a", "SELECT 1 UNION SELECT 2"]
)
def test_validate_accepts_queries(query: str) -> None:
    assert database.validate_query(query).is_valid


def test_runaway_query_is_cancelled(warehouse: Path) -> None:
    endless = "SELECT COUNT(*) FROM range(10000000) a, range(10000000) b WHERE a.range <> b.range"
    result = database.execute_query(endless, timeout=0.3)
    assert result.error_message == "Query cancelled after 0.3 seconds."


def test_repeated_column_names_are_allowed(warehouse: Path) -> None:
    result = database.execute_query("SELECT 1 AS id, 2 AS id, 3 AS id_1, 4 AS id")
    assert result.dataframe is not None
    assert result.dataframe.row(0) == (1, 2, 3, 4)
