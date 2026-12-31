"""Checks against the real database. Skipped when hecks.duckdb is not downloaded."""

import re

import pytest
import sqlglot
from sqlglot import exp

from evaluation.evaluate import load_eval_cases
from framework.database import DATABASE_PATH
from framework.guides import GUIDES_DIR, load_guides
from framework.prompt import starting_points
from framework.xray import Impact, xray

pytestmark = pytest.mark.skipif(
    not DATABASE_PATH.is_file(), reason="hecks.duckdb is not downloaded"
)

CASES = load_eval_cases(GUIDES_DIR.parent / "evals_hard.json")


@pytest.mark.parametrize("number", range(1, len(CASES) + 1, 7))
def test_reference_queries_can_be_fully_tested(number: int) -> None:
    case = CASES[number - 1]
    report = xray(case.gold_query, question=case.prompt, guides=load_guides())
    assert report.error is None
    assert report.stable
    assert report.skipped == 0
    assert report.count(Impact.UNKNOWN) == 0


def test_the_average_charge_example_from_the_readme() -> None:
    report = xray(CASES[3].gold_query, question=CASES[3].prompt, guides=load_guides())
    sources = [f.receipt.source if f.receipt else None for f in report.findings]
    assert sources == [
        "credit_card_operations.md:8",
        "credit_card_operations.md:7",
        "credit_card_operations.md:8",
    ]


def test_search_hits_include_the_right_schema_for_almost_every_question() -> None:
    found = 0
    for case in CASES:
        tables = sqlglot.parse_one(case.gold_query, read="duckdb").find_all(exp.Table)
        hints = starting_points(case.prompt).lower()
        found += all(
            f"table {t.db.lower()}." in hints or re.search(rf"schema .*{t.db.lower()}", hints)
            for t in tables
            if t.db
        )
    assert found >= 0.95 * len(CASES)
