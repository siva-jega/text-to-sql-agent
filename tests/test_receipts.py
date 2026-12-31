"""Receipts must cite the right rule, and stay silent rather than guess."""

from framework.guides import GuideLibrary, parse_guide
from framework.receipts import Receipt, find_receipt, relevant_guides

GUIDE = parse_guide(
    "air",
    "# Air Rules (Airline Database)\n\n"
    "- Completed flights have actual departure AND arrival times and Cancelled = 0.\n"
    "- On-time means arriving within 15 minutes.\n"
    "- Charges with charge_code 'RF' are refunds.\n"
    "- Premium members spend over $10,000 in charge volume.\n",
)


def cite(literals: list[str], columns: list[str], question: str = "") -> str | None:
    receipt = find_receipt("filter", literals, columns, question, GUIDE.rules)
    return receipt.source if receipt else None


def test_rules_are_matched_by_value_and_column() -> None:
    assert cite(["15"], ["ArrDelayMinutes"]) == "air.md:4"
    assert cite(["RF"], ["charge_code"]) == "air.md:5"
    assert cite(["10000"], ["charge_volume"]) == "air.md:6"
    assert cite([], ["DepTime"]) == "air.md:3"
    assert cite(["0"], ["Cancelled"]) == "air.md:3"


def test_no_receipt_when_the_value_or_column_is_wrong() -> None:
    assert cite(["30"], ["ArrDelayMinutes"]) is None
    assert cite(["15"], ["Distance"]) is None
    assert cite(["XX"], ["charge_code"]) is None


def test_the_question_wins_over_a_rule() -> None:
    assert cite(["15"], ["delay_minutes"], "Delays over 15 minutes") == "question"
    distinct = find_receipt("distinct", [], [], "How many unique users?", [])
    assert distinct == Receipt("question", "How many unique users?")


def test_guides_are_chosen_by_schema_name() -> None:
    other = parse_guide("wine", "# Wine\n\nAirline food pairs badly.")
    library = GuideLibrary([other, GUIDE])
    assert relevant_guides(library, ["Airline"], "anything") == [GUIDE]
    assert relevant_guides(library, ["unknown"], "wine") == [other]


def test_matches_without_a_value_are_labelled_loose() -> None:
    loose = find_receipt("filter", [], ["DepTime"], "", GUIDE.rules)
    assert loose is not None and loose.label == "air.md:3 (loose match)"
    exact = find_receipt("filter", ["15"], ["ArrDelayMinutes"], "", GUIDE.rules)
    assert exact is not None and exact.label == "air.md:4"
    assert cite([], ["DepTime", "tail_number"]) is None


def test_short_name_parts_do_not_match_by_accident() -> None:
    text = "# Shop\n\n- Use charge_dt and statement_no.\n- Every charge_no is unique.\n"
    rules = parse_guide("shop", text).rules
    receipt = find_receipt("filter", [], ["charge_no"], "", rules)
    assert receipt is not None and receipt.source == "shop.md:4"
    assert find_receipt("filter", [], ["charge_no"], "", rules[:1]) is None
