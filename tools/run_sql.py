"""Tool for running a trial query and looking at the result."""

import polars as pl

from framework.agent import Tool
from framework.database import execute_query, validate_query

MAX_ROWS = 30
MAX_CELL = 120
TIMEOUT = 30.0


def format_rows(frame: pl.DataFrame, max_rows: int = MAX_ROWS) -> str:
    """Write a dataframe as compact text, saying clearly when rows are left out."""
    header = " | ".join(f"{name} ({dtype})" for name, dtype in frame.schema.items())
    lines = [f"{frame.height} rows, {frame.width} columns", header]
    for row in frame.head(max_rows).iter_rows():
        cells = ("NULL" if value is None else str(value) for value in row)
        lines.append(" | ".join(c if len(c) <= MAX_CELL else c[:MAX_CELL] + "..." for c in cells))
    if frame.height > max_rows:
        lines.append(f"... {frame.height - max_rows} more rows not shown")
    return "\n".join(lines)


def run_sql(query: str) -> str:
    """Run one read-only query and return its first rows, or a message that explains the error."""
    validation = validate_query(query)
    if not validation.is_valid:
        return f"Invalid query: {validation.error_message}"
    result = execute_query(query, timeout=TIMEOUT)
    if result.dataframe is None:
        return f"Query failed: {result.error_message}"
    text = format_rows(result.dataframe)
    if result.is_empty:
        text += "\nNo rows. Check filter values with find_values or describe_table."
    return text


RUN_SQL = Tool(
    name="run_sql",
    description=(
        "Run one read-only DuckDB SELECT query and see its first rows. Use it to test ideas "
        "before submitting. Name tables as schema.table."
    ),
    parameters={
        "type": "object",
        "properties": {"query": {"type": "string", "description": "One SELECT query."}},
        "required": ["query"],
    },
    function=run_sql,
)
