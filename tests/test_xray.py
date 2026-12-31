"""Each kind of probe must detect a real effect, and stay quiet when there is none."""

from pathlib import Path

import pytest

from framework.guides import GuideLibrary, parse_guide
from framework.xray import Finding, Impact, summarize, xray


def only(findings: list[Finding], kind: str) -> Finding:
    matches = [f for f in findings if f.probe.kind == kind]
    assert len(matches) == 1
    return matches[0]


def test_filter_that_matters_and_filter_that_does_not(warehouse: Path) -> None:
    report = xray(
        "SELECT SUM(amount) FROM shop.orders WHERE status <> 'Cancelled' AND order_id IS NOT NULL"
    )
    matters, pointless = report.findings
    assert matters.impact == Impact.CHANGES
    assert matters.detail == "120.51 becomes 170.51."
    assert pointless.impact == Impact.NONE
    assert pointless.probe.clause == "order_id IS NOT NULL"
    assert summarize(report) == "1 of 2 tested clauses change the answer, 1 made no difference."


def test_boundary_reports_rows_exactly_on_the_limit(warehouse: Path) -> None:
    on_limit = xray("SELECT COUNT(*) FROM shop.orders WHERE amount >= 10")
    assert only(on_limit.findings, "boundary").detail == "4 becomes 3."
    off_limit = xray("SELECT COUNT(*) FROM shop.orders WHERE amount >= 11")
    assert only(off_limit.findings, "boundary").impact == Impact.NONE


def test_inner_join_that_drops_rows_is_noticed(warehouse: Path) -> None:
    report = xray(
        "SELECT c.full_name, COUNT(o.order_id) FROM shop.customers c "
        "JOIN shop.orders o USING (customer_id) GROUP BY 1"
    )
    finding = only(report.findings, "join")
    assert finding.impact == Impact.CHANGES
    assert "from 3 to 4" in finding.detail


def test_left_join_case_and_distinct(warehouse: Path) -> None:
    report = xray(
        "SELECT COUNT(DISTINCT o.customer_id), SUM(CASE WHEN o.amount < 1 THEN 0 ELSE 1 END) "
        "FROM shop.orders o LEFT JOIN shop.customers c ON c.customer_id = o.customer_id"
    )
    assert only(report.findings, "join").impact == Impact.NONE
    assert only(report.findings, "case").impact == Impact.CHANGES
    assert only(report.findings, "distinct").impact == Impact.CHANGES


def test_conditions_inside_subqueries_are_tested(warehouse: Path) -> None:
    report = xray(
        "WITH big AS (SELECT * FROM shop.orders WHERE (amount > 20 AND status = 'Shipped')) "
        "SELECT COUNT(*) FROM big"
    )
    assert [f.probe.clause for f in report.findings if f.probe.kind == "filter"] == [
        "amount > 20",
        "status = 'Shipped'",
    ]


def test_random_answers_are_flagged_as_unstable(warehouse: Path) -> None:
    assert not xray("SELECT random()").stable
    assert xray("SELECT AVG(amount) FROM shop.orders").stable


def test_probe_limit_is_reported(warehouse: Path) -> None:
    report = xray("SELECT 1 FROM shop.orders WHERE amount > 1 AND amount < 99", max_probes=1)
    assert len(report.findings) == 1
    assert report.skipped == 3


@pytest.mark.parametrize("query", ["DROP TABLE shop.orders", "SELECT nope FROM shop.orders"])
def test_bad_queries_return_an_error(warehouse: Path, query: str) -> None:
    report = xray(query)
    assert report.error
    assert not report.findings


def test_qualify_and_repeated_case_can_be_tested(warehouse: Path) -> None:
    latest = xray(
        "SELECT order_id FROM shop.orders "
        "QUALIFY ROW_NUMBER() OVER (PARTITION BY customer_id ORDER BY order_id) = 1"
    )
    assert only(latest.findings, "filter").impact == Impact.CHANGES
    label = "CASE WHEN status = 'Shipped' THEN 'ok' ELSE 'other' END"
    grouped = xray(f"SELECT {label}, COUNT(*) FROM shop.orders GROUP BY {label}")
    assert only(grouped.findings, "case").impact == Impact.CHANGES


def test_clauses_get_receipts_and_unexplained_ones_stand_out(warehouse: Path) -> None:
    rule = "# Shop rules (shop)\n\n- Orders with status 'Cancelled' are never revenue.\n"
    report = xray(
        "SELECT SUM(amount) FROM shop.orders WHERE status <> 'Cancelled' AND amount <> 100",
        question="What is our revenue?",
        guides=GuideLibrary([parse_guide("shop_rules", rule)]),
    )
    backed, unexplained = report.findings
    assert backed.receipt is not None and backed.receipt.source == "shop_rules.md:3"
    assert not backed.is_unexplained
    assert unexplained.is_unexplained


def test_missing_rules_are_pointed_out(warehouse: Path) -> None:
    rules = (
        "# Shop rules (shop)\n\n"
        "- Orders with status 'Cancelled' are never revenue.\n"
        "- Use customer_id, not names, to join.\n"
        "- The status of a project is reported weekly.\n"
    )
    library = GuideLibrary([parse_guide("shop_rules", rules)])
    missed = xray("SELECT SUM(amount) FROM shop.orders", "What is our revenue?", library)
    assert [rule.line for rule in missed.overlooked] == [3, 4]
    followed = xray(
        "SELECT SUM(amount) FROM shop.orders WHERE status <> 'Cancelled'", "Revenue?", library
    )
    assert [rule.line for rule in followed.overlooked] == [4]
