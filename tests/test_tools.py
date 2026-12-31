"""What the model reads back from each tool."""

import inspect
from pathlib import Path

import pytest

from framework import guides
from framework.agent import ANSWER_SUBMITTED_PREFIX
from tools.explore import describe_table, find_tables, find_values
from tools.registry import all_tools
from tools.rules import read_guide, search_guides
from tools.run_sql import run_sql
from tools.submit_answer import submit_answer
from tools.xray_sql import xray_sql


def test_run_sql_shows_rows_and_says_what_is_hidden(warehouse: Path) -> None:
    assert (
        run_sql("SELECT 1 AS n, NULL AS m") == "1 rows, 2 columns\nn (Int32) | m (Int32)\n1 | NULL"
    )
    assert "... 70 more rows not shown" in run_sql("SELECT * FROM range(100)")


def test_run_sql_explains_problems(warehouse: Path) -> None:
    assert run_sql("DELETE FROM shop.orders").startswith("Invalid query")
    assert run_sql("SELECT nope FROM shop.orders").startswith("Query failed")
    assert "No rows" in run_sql("SELECT * FROM shop.orders WHERE status = 'cancelled'")


def test_explore_tools(warehouse: Path) -> None:
    assert find_tables("customer orders").startswith("shop.orders")
    assert len(find_tables("shop").splitlines()) == 2
    description = describe_table("shop.orders")
    assert "status VARCHAR, values: 'Cancelled', 'Shipped'" in description
    assert "orders.customer_id = customers.customer_id" in description
    assert "Similar tables: shop.orders" in describe_table("orders")
    assert find_values("CANCEL", "shop") == "shop.orders.status = 'Cancelled' (1 rows)"


def test_guide_tools() -> None:
    assert "airline_operations" in search_guides("Airline flight delays")
    assert read_guide("airline_operations.md").startswith("# Airline")
    assert "airline_operations" in read_guide("airline")


def test_xray_tool_points_at_suspicious_clauses(warehouse: Path) -> None:
    text = xray_sql("SELECT SUM(amount) FROM shop.orders WHERE amount < 77", "Total sales?")
    assert "no wording in the question or guides was found" in text


def test_broken_answers_are_sent_back_instead_of_submitted(warehouse: Path) -> None:
    query = "SELECT COUNT(*) FROM shop.orders"
    assert submit_answer(query) == ANSWER_SUBMITTED_PREFIX + query
    for bad in ("SELECT nope FROM shop.orders", "The answer is 42"):
        assert submit_answer(bad).startswith("Not submitted")


@pytest.mark.parametrize("tool", all_tools().values(), ids=lambda tool: tool.name)
def test_declared_parameters_match_the_function(tool) -> None:  # noqa: ANN001
    accepted = inspect.signature(tool.function).parameters
    assert set(tool.parameters["properties"]) == set(accepted)


def test_tables_point_to_their_rules(
    warehouse: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = tmp_path / "guides"
    folder.mkdir()
    (folder / "sales.md").write_text("# Sales (shop Database)\n\n- Be exact.\n")
    monkeypatch.setattr(guides, "GUIDES_DIR", folder)
    hint = "Business rules for shop: read_guide(sales)"
    assert find_tables("orders").endswith(hint)
    assert describe_table("shop.orders").endswith(hint)


def test_a_rule_that_exists_may_still_not_apply(
    warehouse: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = tmp_path / "guides"
    folder.mkdir()
    (folder / "sales.md").write_text("# shop\n\n- Averages exclude any amount under 5.\n")
    monkeypatch.setattr(guides, "GUIDES_DIR", folder)
    text = xray_sql("SELECT SUM(amount) FROM shop.orders WHERE amount >= 5", "Total sales?")
    assert "is this rule about the measure in the question?" in text
