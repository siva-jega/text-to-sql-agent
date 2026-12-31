"""Tools for finding and reading the business-rule guides."""

from framework.agent import Tool
from framework.guides import load_guides


def search_guides(query: str) -> str:
    """List the guides that best match a topic, schema or table."""
    guides = load_guides().search(query, limit=4)
    if not guides:
        return "No guide matches. The question may not need business rules."
    return "\n".join(f"{guide.name}: {guide.title}" for guide in guides)


def read_guide(name: str) -> str:
    """Return the full text of one guide. Exceptions are often at the end, so nothing is cut."""
    library = load_guides()
    guide = library.find(name)
    if guide is None:
        matches = ", ".join(g.name for g in library.search(name.replace("_", " "), limit=4))
        return f"There is no guide {name!r}. Closest: {matches or 'none'}."
    return guide.text


SEARCH_GUIDES = Tool(
    name="search_guides",
    description=(
        "Find the company's business-rule guides for a topic. They define terms and exclusions "
        "that change the correct answer."
    ),
    parameters={
        "type": "object",
        "properties": {
            "query": {"type": "string", "description": "Topic words and the schema name."}
        },
        "required": ["query"],
    },
    function=search_guides,
)
READ_GUIDE = Tool(
    name="read_guide",
    description="Read one business-rule guide in full.",
    parameters={
        "type": "object",
        "properties": {"name": {"type": "string", "description": "Guide name from the search."}},
        "required": ["name"],
    },
    function=read_guide,
)
