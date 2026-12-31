"""Tools for finding tables, understanding columns and looking up stored values."""

from collections.abc import Iterable

from framework.agent import Tool
from framework.catalog import Catalog, ColumnProfile, Table, load_catalog, profile_table
from framework.catalog import find_values as search_values
from framework.guides import load_guides
from framework.receipts import guides_for_schemas

MAX_COLUMNS_LISTED = 40


def _suggest(catalog: Catalog, name: str) -> str:
    matches = ", ".join(table.full_name for table in catalog.search(name, 5))
    return f"Similar tables: {matches}" if matches else "Use find_tables to search."


def _one_line(table: Table) -> str:
    names = [column.name for column in table.columns]
    shown = ", ".join(names[:MAX_COLUMNS_LISTED])
    if len(names) > MAX_COLUMNS_LISTED:
        shown += f", ... ({len(names) - MAX_COLUMNS_LISTED} more)"
    return f"{table.full_name} (~{table.rows:,} rows): {shown}"


def _guide_hint(schemas: Iterable[str]) -> list[str]:
    """Point to the rules for these schemas. Models tend to skip rules nobody mentions."""
    lines: list[str] = []
    for schema in dict.fromkeys(schemas):
        names = [guide.name for guide in guides_for_schemas(load_guides(), [schema])]
        if names:
            lines.append(f"Business rules for {schema}: read_guide({' or '.join(names)})")
    return lines


def find_tables(query: str) -> str:
    """Search tables by topic, or list every table when given a schema name."""
    catalog = load_catalog()
    tables = catalog.in_schema(query) or catalog.search(query)
    if not tables:
        return "No tables match. Try other words, or one of these schemas: " + ", ".join(
            catalog.schemas
        )
    lines = [_one_line(table) for table in tables]
    return "\n".join(lines + _guide_hint(table.schema for table in tables))


def _describe_column(profile: ColumnProfile) -> str:
    text = f"- {profile.column.name} {profile.column.type}"
    if profile.null_percent:
        text += f", {profile.null_percent:g}% NULL"
    if profile.values:
        text += f", values: {', '.join(repr(value) for value in profile.values)}"
    elif profile.minimum is not None:
        text += f", ~{profile.distinct:,} distinct, {profile.minimum!r} to {profile.maximum!r}"
    return text


def describe_table(table: str) -> str:
    """Show each column's type, nulls and values, plus likely joins."""
    catalog = load_catalog()
    found = catalog.find(table)
    if found is None:
        return f"There is no table {table!r}. {_suggest(catalog, table)}"
    lines = [f"{found.full_name}, ~{found.rows:,} rows"]
    if found.is_sampled:
        lines.append("Values come from a sample, so rare ones may be missing.")
    lines += [_describe_column(profile) for profile in profile_table(found)]
    if joins := catalog.likely_joins(found):
        lines.append("Likely joins (guessed from names):")
        lines += [f"- {left} = {right}" for left, right in joins[:15]]
    lines += _guide_hint([found.schema])
    return "\n".join(lines)


def find_values(text: str, schema: str) -> str:
    """Find how a value is really spelled in the text columns of one schema."""
    catalog = load_catalog()
    tables = catalog.in_schema(schema)
    if not tables:
        return f"There is no schema {schema!r}. {_suggest(catalog, schema)}"
    if not text.strip():
        return "Give some text to look for."
    matches = search_values(text.strip(), tables)
    if not matches:
        return f"No text column in {schema} contains {text!r}."
    return "\n".join(f"{column} = {value[:120]!r} ({n:,} rows)" for column, value, n in matches)


def _text_parameters(**descriptions: str) -> dict[str, object]:
    return {
        "type": "object",
        "properties": {
            name: {"type": "string", "description": text} for name, text in descriptions.items()
        },
        "required": list(descriptions),
    }


FIND_TABLES = Tool(
    name="find_tables",
    description="Search the warehouse for tables about a topic, or list all tables of one schema.",
    parameters=_text_parameters(query="Topic words such as 'flight delays', or a schema name."),
    function=find_tables,
)
DESCRIBE_TABLE = Tool(
    name="describe_table",
    description="Show a table's columns, types, NULL share, example values and likely joins.",
    parameters=_text_parameters(table="Table name as schema.table."),
    function=describe_table,
)
FIND_VALUES = Tool(
    name="find_values",
    description="Find the exact spelling of a stored value before filtering on it.",
    parameters=_text_parameters(text="Text to look for, any case.", schema="Schema to search."),
    function=find_values,
)
