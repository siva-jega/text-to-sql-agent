"""Database tooling for executing SQL queries against the consolidated DuckDB database.

All CTU Relational databases are consolidated into a single DuckDB file (hecks.duckdb)
with each original database as its own schema. Queries use schema.table syntax.

Example:
    >>> result = execute_query("SELECT * FROM financial.account LIMIT 10")
    >>> if result.is_success:
    ...     print(result.dataframe)
"""

import threading
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path

import duckdb
import polars as pl
import sqlglot
from sqlglot import exp
from sqlglot.errors import SqlglotError

# Path to the consolidated database file
DATABASE_PATH = Path(__file__).parent.parent / "hecks.duckdb"
DATABASE_ZIP_PATH = DATABASE_PATH.with_name("hecks.duckdb.zip")

_LFS_POINTER_PREFIX = b"version https://git-lfs"


# Applied to every connection. DuckDB's read_only flag protects the database file only: a
# query could still read any local file (including .env) or write one with COPY.
_SANDBOX: dict[str, str | bool | int | float | list[str]] = {
    "enable_external_access": False,
    "lock_configuration": True,
}


class DatabaseNotReadyError(Exception):
    """Raised when hecks.duckdb is missing or cannot be opened."""


def connect(database_path: Path | None = None) -> duckdb.DuckDBPyConnection:
    """Open the database read-only, with no access to other files or the network."""
    path = database_path or DATABASE_PATH
    return duckdb.connect(str(path), read_only=True, config=_SANDBOX)


def check_database(
    database_path: Path | None = None,
    zip_path: Path = DATABASE_ZIP_PATH,
) -> int:
    """Confirm the database file is in place and opens.

    Returns:
        The number of schemas in the database.

    Raises:
        DatabaseNotReadyError: With the commands that fix the problem.
    """
    database_path = database_path or DATABASE_PATH
    if not database_path.is_file():
        if zip_path.is_file():
            with open(zip_path, "rb") as f:
                is_lfs_pointer = f.read(len(_LFS_POINTER_PREFIX)) == _LFS_POINTER_PREFIX
            if is_lfs_pointer:
                raise DatabaseNotReadyError(
                    f"{zip_path.name} is a Git LFS pointer, not the real archive. "
                    "Git LFS was not installed when you cloned. Run:\n"
                    "  brew install git-lfs   # or see https://git-lfs.com\n"
                    "  git lfs install\n"
                    "  git lfs pull\n"
                    f"  unzip {zip_path.name}"
                )
            raise DatabaseNotReadyError(
                f"{database_path.name} is missing. Run:\n  unzip {zip_path.name}"
            )
        raise DatabaseNotReadyError(
            f"Neither {database_path.name} nor {zip_path.name} is in the repository root. "
            "Run `git lfs pull` and then `unzip hecks.duckdb.zip`."
        )

    try:
        conn = connect(database_path)
    except duckdb.Error as e:
        raise DatabaseNotReadyError(
            f"{database_path.name} exists but DuckDB cannot open it ({e}). "
            f"Delete it and run `unzip {zip_path.name}` again."
        ) from e
    try:
        row = conn.execute(
            "SELECT COUNT(DISTINCT table_schema) FROM information_schema.tables "
            "WHERE table_schema NOT IN ('information_schema', 'pg_catalog')"
        ).fetchone()
    finally:
        conn.close()
    return int(row[0]) if row else 0


@dataclass
class QueryValidationResult:
    """Result of SQL query validation."""

    is_valid: bool
    error_message: str | None = None


def validate_query(query: str) -> QueryValidationResult:
    """Check that a string is exactly one readable SELECT query, using SQLGlot.

    Args:
        query: (Potentially invalid) SQL query string.

    Returns:
        QueryValidationResult with is_valid=True for a single parseable SELECT,
        False with error_message otherwise.
    """
    try:
        statements = [s for s in sqlglot.parse(query, read="duckdb") if s is not None]
    except SqlglotError as e:
        return QueryValidationResult(is_valid=False, error_message=str(e))
    if len(statements) != 1:
        return QueryValidationResult(
            is_valid=False, error_message=f"Expected one SQL statement, found {len(statements)}."
        )
    if not isinstance(statements[0], exp.Query):
        return QueryValidationResult(
            is_valid=False, error_message="Only SELECT queries (including WITH) are allowed."
        )
    return QueryValidationResult(is_valid=True)


@dataclass
class QueryExecutionResult:
    """Result of executing a SQL query.

    Attributes:
        dataframe: The query results as a Polars DataFrame, or None if error.
        error_message: Error message if execution failed, None otherwise.
    """

    dataframe: pl.DataFrame | None
    error_message: str | None = None

    @property
    def is_success(self) -> bool:
        """Return True if the query executed successfully."""
        return self.error_message is None

    @property
    def is_empty(self) -> bool:
        """Return True if the query succeeded but returned no rows."""
        return self.is_success and self.dataframe is not None and self.dataframe.is_empty()


def _unique_names(names: list[str]) -> list[str]:
    """Rename repeated columns: Polars rejects `SELECT a.id, b.id`, which is valid SQL."""
    unique: list[str] = []
    for name in names:
        candidate, suffix = name, 1
        while candidate in unique:
            candidate, suffix = f"{name}_{suffix}", suffix + 1
        unique.append(candidate)
    return unique


def execute_query(query: str, timeout: float | None = None) -> QueryExecutionResult:
    """Execute a SQL query against the consolidated database.

    Queries should use schema.table syntax (e.g., "SELECT * FROM financial.account").

    Args:
        query: SQL query string with schema-qualified table names.
        timeout: Seconds before the query is cancelled. None means no limit.

    Returns:
        QueryExecutionResult containing either:
        - A Polars DataFrame with the query results (on success)
        - An error message describing what went wrong (on failure)

    Example:
        >>> result = execute_query("SELECT * FROM financial.account LIMIT 10")
        >>> if result.is_success:
        ...     print(result.dataframe)
        ... else:
        ...     print(f"Error: {result.error_message}")
    """
    try:
        conn = connect()
    except duckdb.Error as e:
        return QueryExecutionResult(dataframe=None, error_message=f"DuckDB error: {e}")
    timer = threading.Timer(timeout, conn.interrupt) if timeout is not None else None
    try:
        if timer:
            timer.start()
        result = conn.execute(query)
        table = result.fetch_arrow_table()
        df = pl.DataFrame(table.rename_columns(_unique_names(table.column_names)))
        return QueryExecutionResult(dataframe=df)
    except duckdb.InterruptException:
        return QueryExecutionResult(
            dataframe=None, error_message=f"Query cancelled after {timeout:g} seconds."
        )
    except duckdb.Error as e:
        return QueryExecutionResult(dataframe=None, error_message=f"DuckDB error: {e}")
    except Exception as e:
        return QueryExecutionResult(dataframe=None, error_message=str(e))
    finally:
        if timer:
            timer.cancel()
            timer.join()  # Never interrupt a connection that is already closed.
        conn.close()


# Helpers for exploring the warehouse. They raise duckdb.Error if the database cannot be
# opened, so a broken setup is not mistaken for an empty warehouse.


def list_schemas() -> list[str]:
    """List all schemas that contain tables, sorted by name."""
    with closing(connect()) as conn:
        rows = conn.execute("""
            SELECT DISTINCT table_schema
            FROM information_schema.tables
            WHERE table_schema NOT IN ('information_schema', 'pg_catalog')
            ORDER BY table_schema
        """).fetchall()
    return [row[0] for row in rows]


def list_tables(schema_name: str) -> list[str] | None:
    """List the tables in a schema, or return None if there is no such schema."""
    with closing(connect()) as conn:
        rows = conn.execute(
            """
            SELECT table_name
            FROM information_schema.tables
            WHERE table_schema = ? AND table_type = 'BASE TABLE'
            ORDER BY table_name
            """,
            [schema_name],
        ).fetchall()
    return [row[0] for row in rows] or None


def describe_table(schema_name: str, table_name: str) -> list[str]:
    """List a table's columns as "name (TYPE, nullable)", or [] if there is no such table."""
    with closing(connect()) as conn:
        rows = conn.execute(
            """
            SELECT column_name, data_type, is_nullable
            FROM information_schema.columns
            WHERE table_schema = ? AND table_name = ?
            ORDER BY ordinal_position
            """,
            [schema_name, table_name],
        ).fetchall()
    return [
        f"{name} ({data_type}{', nullable' if nullable == 'YES' else ''})"
        for name, data_type, nullable in rows
    ]
