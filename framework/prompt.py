"""Build the system prompt, including a short overview of this warehouse and its guides."""

import duckdb

from framework.catalog import load_catalog
from framework.guides import load_guides

BASE_PROMPT = """\
You are an autonomous SQL agent for a DuckDB warehouse. Work independently: never ask the user \
for clarification. If something is unclear, make the most reasonable assumption.

Finish EVERY task by calling submit_answer with one valid SELECT query whose result answers the \
question. Never give the answer as plain text."""

WORKFLOW = """\
How to work:
1. Find the business rules: call search_guides, then read_guide for the guide that covers the \
schema you will use. Read all of it. Later sections often limit or override earlier rules.
2. Find the tables with find_tables, then call describe_table for each one you use. Never guess \
column names or stored values; use find_values to check spelling.
3. Apply every rule that covers what was asked. Do not apply rules about other metrics.
4. Try the query with run_sql and check that the rows look sensible.
5. Call xray_sql once on the final query, and settle each CHECK line. A CHECK is a question, not \
an order: keep a filter that a rule requires even if it removes nothing today.
6. Call submit_answer.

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
