"""The audit must separate rules that are tested from rules that are only written down."""

from pathlib import Path

from rich.console import Console

from evaluation.audit import print_audit, run_audit, to_dict
from evaluation.evaluate import EvalCase
from framework.guides import GuideLibrary, parse_guide

RULES = "# shop\n\n- Skip orders with status 'Cancelled'.\n- Skip orders with status 'Lost'.\n"


def test_audit_finds_tested_rules_and_blind_spots(warehouse: Path) -> None:
    query = "SELECT SUM(amount) FROM shop.orders WHERE status <> 'Cancelled' AND status <> 'Lost'"
    audit = run_audit(
        [EvalCase(prompt="Total sales?", gold_query=query)],
        GuideLibrary([parse_guide("shop", RULES)]),
    )
    result = to_dict(audit)
    assert result["rules_tested"] == ["shop.md:3"]
    assert result["blind_spots"] == [{"case": 1, "clause": "status <> 'Lost'", "rule": "shop.md:4"}]
    console = Console(record=True, width=100)
    print_audit(audit, console)
    assert "1 of 2 written rules" in console.export_text()
