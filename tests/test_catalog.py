"""Discovery of tables, joins and values."""

from pathlib import Path

from framework.catalog import find_values, load_catalog, profile_table, quote


def test_search_and_lookup(warehouse: Path) -> None:
    catalog = load_catalog()
    assert catalog.schemas == ["shop"]
    assert catalog.search("customer country")[0].name == "customers"
    table = catalog.find('SHOP."orders"')
    assert table is not None and table.rows == 5
    assert catalog.find("shop.nothing") is None


def test_likely_joins_use_key_names(warehouse: Path) -> None:
    catalog = load_catalog()
    orders = catalog.find("shop.orders")
    assert orders is not None
    assert catalog.likely_joins(orders) == [("orders.customer_id", "customers.customer_id")]


def test_profile_lists_values_and_nulls(warehouse: Path) -> None:
    catalog = load_catalog()
    orders, customers = catalog.find("shop.orders"), catalog.find("shop.customers")
    assert orders is not None and customers is not None
    status = next(p for p in profile_table(orders) if p.column.name == "status")
    assert status.values == ("Cancelled", "Shipped")
    country = next(p for p in profile_table(customers) if p.column.name == "country")
    assert country.null_percent == 25


def test_find_values_shows_the_exact_spelling(warehouse: Path) -> None:
    assert find_values("cancel", load_catalog().tables) == [("shop.orders.status", "Cancelled", 1)]


def test_quote_only_when_needed() -> None:
    assert quote("orders") == "orders"
    assert quote("Order Details") == '"Order Details"'
