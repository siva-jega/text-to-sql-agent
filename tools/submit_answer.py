"""Tool for submitting a final SQL query answer to the evaluation pipeline."""

from framework.agent import ANSWER_SUBMITTED_PREFIX, Tool
from framework.database import execute_query, validate_query


TIMEOUT = 60.0


def submit_answer(query: str) -> str:
    """Submit a SQL query as the final answer, if it runs.

    A query that fails is sent back with the reason, so the agent can repair it instead of
    ending with an answer that cannot be scored.

    Args:
        query: The SQL query to submit as the final answer.

    Returns:
        The prefix that ends the run, followed by the query; or the reason for the rejection.
    """
    validation = validate_query(query)
    if not validation.is_valid:
        return f"Not submitted. Invalid query: {validation.error_message}"
    result = execute_query(query, timeout=TIMEOUT)
    if not result.is_success:
        return f"Not submitted. Query failed: {result.error_message}"
    # Return the prefix followed by the query. The prefix signals the agent to stop.
    # IMPORTANT: Do not add any text after the query - the extraction logic in the evals
    # takes everything after the prefix as the query.
    return f"{ANSWER_SUBMITTED_PREFIX}{query}"


SUBMIT_ANSWER: Tool = Tool(
    name="submit_answer",
    description=(
        "Submit your final SQL query as the answer to the current question. "
        "Use this tool when you are confident that your query correctly "
        "answers the question."
    ),
    parameters={
        "type": "object",
        "properties": {
            "query": {
                "type": "string",
                "description": (
                    "The final SQL query to submit as your answer. "
                    "Must be valid SQL syntax with table names qualified "
                    "by schema names (e.g., 'SELECT * FROM schema.table')."
                ),
            },
        },
        "required": ["query"],
    },
    function=submit_answer,
)
