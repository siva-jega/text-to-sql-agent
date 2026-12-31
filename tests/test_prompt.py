"""The system prompt adapts to the tools and the warehouse."""

from pathlib import Path

from framework.prompt import build_system_prompt, starting_points


def test_prompt_lists_what_is_in_this_warehouse(warehouse: Path) -> None:
    prompt = build_system_prompt({"find_tables", "submit_answer"})
    assert "Schemas: shop\n" in prompt
    assert "airline_operations" in prompt


def test_prompt_without_tools_does_not_mention_them() -> None:
    assert "find_tables" not in build_system_prompt({"submit_answer"})


def test_question_comes_with_search_hits(warehouse: Path) -> None:
    hints = starting_points("Which customers ordered the most?")
    assert "- table shop.customers" in hints
    assert starting_points("zzz") == ""
