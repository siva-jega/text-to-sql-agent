"""Build the system prompt, including a short overview of this warehouse and its guides."""

import duckdb

from framework.catalog import load_catalog
from framework.guides import GuideLibrary, load_guides
from framework.receipts import guides_for_schemas

BASE_PROMPT = """\
You are an autonomous SQL agent for a DuckDB warehouse. Work independently: never ask the user \
for clarification. If something is unclear, make the most reasonable assumption.

Finish EVERY task by calling submit_answer with one valid SELECT query whose result answers the \
question. Never give the answer as plain text."""

WORKFLOW = """\
How to work:
1. Compare the search hits given with the question and pick the schema that fits its words best.
2. Call read_guide for the guide that covers that schema (search_guides finds others). \
Read all of it. Later sections often limit or override earlier rules.
3. Find the tables with find_tables, then call describe_table for each one you use. Never guess \
column names or stored values; use find_values to check spelling.
4. Apply every rule that covers what was asked. Do not apply rules about other metrics.
5. Try the query with run_sql and check that the rows look sensible.
6. Call xray_sql once on the final query, and settle each CHECK line. A CHECK is a question, not \
an order: keep a filter that a rule requires even if it removes nothing today.
7. Call submit_answer.

Details that decide whether the answer is right:
- Return exactly the columns asked for, one row per item asked for.
- Round only if asked. Keep percentages and fractions in the unit the question uses.
- For "top N", order by the measure and then by the stated tie-break, and use LIMIT N.
- Join on keys, and make sure a join does not repeat rows before you SUM or COUNT."""


def build_system_prompt(tool_names: set[str]) -> str:
    """Describe the job and, when the agent can explore, what there is to explore."""
    if "find_tables" not in tool_names:
        return BASE_PROMPT
    parts = [BASE_PROMPT, WORKFLOW]
    try:
        parts.append("Schemas: " + ", ".join(load_catalog().schemas))
    except duckdb.Error:
        pass  # The tools will report the database problem in detail.
    if guides := load_guides().guides:
        parts.append("Guides: " + ", ".join(guide.name for guide in guides))
    return "\n\n".join(parts)


def starting_points(question: str) -> str:
    """Search tables and guides for the question, so the model starts in the right place.

    Models tend to pick a schema by its name. These hits give them something better to go on.
    """
    try:
        catalog = load_catalog()
    except duckdb.Error:
        return ""
    lines = [f"- table {table.full_name}" for table in catalog.search(question, limit=5)]
    library = load_guides()
    for guide in library.search(question, limit=2):
        single = GuideLibrary([guide])
        schemas = [s for s in catalog.schemas if guides_for_schemas(single, [s])]
        about = f" (schema {', '.join(schemas)})" if schemas else ""
        lines.append(f"- guide {guide.name}{about}")
    if not lines:
        return ""
    return "\n\nSearch hits for this question. Some may be wrong:\n" + "\n".join(lines)
