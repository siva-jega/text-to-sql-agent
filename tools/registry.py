"""The one list of tools, shared by the evaluation script and the interactive session."""

from framework.agent import Tool
from tools.explore import DESCRIBE_TABLE, FIND_TABLES, FIND_VALUES
from tools.rules import READ_GUIDE, SEARCH_GUIDES
from tools.run_sql import RUN_SQL
from tools.submit_answer import SUBMIT_ANSWER
from tools.xray_sql import XRAY_SQL


def all_tools() -> dict[str, Tool]:
    """Return every tool by name, in the order the agent usually needs them."""
    tools = [
        SEARCH_GUIDES,
        READ_GUIDE,
        FIND_TABLES,
        DESCRIBE_TABLE,
        FIND_VALUES,
        RUN_SQL,
        XRAY_SQL,
        SUBMIT_ANSWER,
    ]
    return {tool.name: tool for tool in tools}
