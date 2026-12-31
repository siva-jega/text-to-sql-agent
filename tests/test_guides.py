"""Guide parsing and search."""

from pathlib import Path

from framework.guides import load_guides, parse_guide

TEXT = """# Shop Rules (shop Database)

Intro line.

## Orders

- **Cancelled** orders are excluded
  from every metric.
- Orders of $0.01 are tests.
"""


def test_rules_are_split_and_citable() -> None:
    guide = parse_guide("shop_rules", TEXT)
    assert guide.title == "Shop Rules (shop Database)"
    assert [rule.text for rule in guide.rules] == [
        "Intro line.",
        "Cancelled orders are excluded from every metric.",
        "Orders of $0.01 are tests.",
    ]
    assert guide.rules[1].citation == "shop_rules.md:7"
    assert guide.rules[1].section == "Orders"


def test_library_search_and_lookup(tmp_path: Path) -> None:
    (tmp_path / "shop_rules.md").write_text(TEXT, encoding="utf-8")
    (tmp_path / "wine.md").write_text("# Wine\n\n- Red or white.\n", encoding="utf-8")
    library = load_guides(tmp_path)
    assert library.search("cancelled orders")[0].name == "shop_rules"
    assert library.find("WINE.md") is not None
    assert library.find("beer") is None
