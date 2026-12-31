"""What is in the warehouse: tables, columns, sizes, likely joins and value profiles.

Everything is read from the database when needed. Nothing here is specific to one warehouse.
"""

from collections.abc import Iterable
from contextlib import closing
from dataclasses import dataclass
from functools import cached_property, lru_cache
from pathlib import Path

from framework import database
from framework.search import SearchIndex

PROFILE_ROWS = 20_000_000  # Larger tables are profiled from a sample of this size.
MAX_LISTED_VALUES = 12
_MAX_VALUE_LENGTH = 60


@dataclass(frozen=True)
class Column:
    """One column of a table."""

    name: str
    type: str


@dataclass(frozen=True)
class Table:
    """One table, with an estimated row count."""

    schema: str
    name: str
    rows: int
    columns: tuple[Column, ...]

    @property
    def is_sampled(self) -> bool:
        """True if the table is too large to profile in full, so rare values can be missed."""
        return self.rows > PROFILE_ROWS

    @property
    def full_name(self) -> str:
        """The name to use in SQL."""
        return f"{quote(self.schema)}.{quote(self.name)}"


@dataclass(frozen=True)
class ColumnProfile:
    """What the values in a column look like."""

    column: Column
    null_percent: float
    distinct: int
    minimum: str | None
    maximum: str | None
    values: tuple[str, ...]  # Every value, if there are only a few.


def quote(identifier: str) -> str:
    """Quote an identifier only when SQL needs it."""
    if identifier.isidentifier() and identifier.isascii():
        return identifier
    escaped = identifier.replace('"', '""')
    return f'"{escaped}"'


def _always_quote(identifier: str) -> str:
    escaped = identifier.replace('"', '""')
    return f'"{escaped}"'


class Catalog:
    """All tables in the warehouse, with search."""

    def __init__(self, tables: Iterable[Table]) -> None:
        self.tables = list(tables)

    @cached_property
    def _index(self) -> SearchIndex:
        return SearchIndex(
            [
                f"{t.schema} {t.schema} {t.name} {t.name} " + " ".join(c.name for c in t.columns)
                for t in self.tables
            ]
        )

    @property
    def schemas(self) -> list[str]:
        """Schema names in alphabetical order."""
        return sorted({table.schema for table in self.tables})

    def search(self, query: str, limit: int = 8) -> list[Table]:
        """Find tables whose schema, name or columns match the query."""
        return [self.tables[position] for position, _ in self._index.search(query, limit)]

    def find(self, name: str) -> Table | None:
        """Look up `schema.table`, ignoring case and quotes."""
        wanted = name.replace('"', "").strip().lower()
        for table in self.tables:
            if f"{table.schema}.{table.name}".lower() == wanted:
                return table
        return None

    def in_schema(self, schema: str) -> list[Table]:
        """List the tables of one schema, ignoring case."""
        return [t for t in self.tables if t.schema.lower() == schema.strip().lower()]

    def likely_joins(self, table: Table) -> list[tuple[str, str]]:
        """Guess joins inside the schema from matching key names.

        Many warehouses declare no foreign keys, so names are the only hint. Returns pairs such
        as ("orders.customer_id", "customers.customer_id").
        """
        joins: list[tuple[str, str]] = []
        for other in self.in_schema(table.schema):
            if other == table:
                continue
            for mine in table.columns:
                for theirs in other.columns:
                    if mine.type == theirs.type and _same_key(table, mine, other, theirs):
                        joins.append((f"{table.name}.{mine.name}", f"{other.name}.{theirs.name}"))
        return joins


def _plain(name: str) -> str:
    return name.lower().replace("_", "")


def _same_key(table: Table, mine: Column, other: Table, theirs: Column) -> bool:
    """Match customer_id with customer_id, and customer_id with customer.id."""
    a, b = _plain(mine.name), _plain(theirs.name)
    if a == b:
        return len(a) > 2 and a.endswith(("id", "no", "number", "code", "key", "nr"))
    mine_name, other_name = _plain(table.name).rstrip("s"), _plain(other.name).rstrip("s")
    return (b == "id" and a == f"{other_name}id") or (a == "id" and b == f"{mine_name}id")


def load_catalog() -> Catalog:
    """Read the catalog of the current database. The result is cached per database file."""
    return _load_catalog(database.DATABASE_PATH)


@lru_cache(maxsize=4)
def _load_catalog(path: Path) -> Catalog:
    with closing(database.connect(path)) as conn:
        columns: dict[tuple[str, str], list[Column]] = {}
        for schema, table, column, data_type in conn.execute(
            "SELECT schema_name, table_name, column_name, data_type FROM duckdb_columns() "
            "WHERE NOT internal ORDER BY schema_name, table_name, column_index"
        ).fetchall():
            columns.setdefault((schema, table), []).append(Column(column, data_type))
        sizes = conn.execute(
            "SELECT schema_name, table_name, estimated_size FROM duckdb_tables() "
            "WHERE NOT internal ORDER BY schema_name, table_name"
        ).fetchall()
    return Catalog(
        Table(schema, name, rows, tuple(columns.get((schema, name), [])))
        for schema, name, rows in sizes
    )


def profile_table(table: Table) -> list[ColumnProfile]:
    """Measure nulls, distinct counts, ranges and common values for every column."""
    source = f"SELECT * FROM {table.full_name}"
    if table.is_sampled:
        source += f" USING SAMPLE reservoir({PROFILE_ROWS} ROWS) REPEATABLE (0)"
    with closing(database.connect()) as conn:
        summary = conn.execute(
            "SELECT column_name, null_percentage, approx_unique, min, max "
            f"FROM (SUMMARIZE {source})"
        ).fetchall()
        few = [name for name, _, distinct, _, _ in summary if distinct <= MAX_LISTED_VALUES]
        listed: dict[str, list[object]] = {}
        if few:
            picks = ", ".join(f"list_sort(list(DISTINCT {_always_quote(n)}))" for n in few)
            row = conn.execute(f"SELECT {picks} FROM ({source})").fetchone()
            listed = dict(zip(few, row or (), strict=False))
    by_name = {column.name: column for column in table.columns}
    return [
        ColumnProfile(
            column=by_name[name],
            null_percent=float(nulls or 0),
            distinct=distinct,
            minimum=_shorten(low),
            maximum=_shorten(high),
            values=tuple(str(_shorten(v)) for v in (listed.get(name) or []) if v is not None),
        )
        for name, nulls, distinct, low, high in summary
    ]


def _shorten(value: object) -> str | None:
    if value is None:
        return None
    text = str(value)
    return text if len(text) <= _MAX_VALUE_LENGTH else text[: _MAX_VALUE_LENGTH - 3] + "..."


def find_values(text: str, tables: Iterable[Table], limit: int = 20) -> list[tuple[str, str, int]]:
    """Find stored text that contains `text`, as (column, value, row count), commonest first."""
    found: list[tuple[str, str, int]] = []
    with closing(database.connect()) as conn:
        for table in tables:
            for column in table.columns:
                if column.type != "VARCHAR":
                    continue
                name = _always_quote(column.name)
                rows = conn.execute(
                    f"SELECT {name}, COUNT(*) FROM {table.full_name} "
                    f"WHERE contains(lower({name}), lower(?)) "
                    "GROUP BY 1 ORDER BY 2 DESC, 1 LIMIT 5",
                    [text],
                ).fetchall()
                found += [(f"{table.full_name}.{column.name}", v, n) for v, n in rows]
    found.sort(key=lambda item: (item[1].lower() != text.lower(), -item[2]))
    return found[:limit]
