"""Keyword search over identifiers and prose."""

from framework.search import SearchIndex, tokenize


def test_tokenize_splits_identifiers() -> None:
    assert tokenize("ArrDelayMinutes") == ["arr", "delay", "minute"]
    assert tokenize("order_id") == ["order", "id"]
    assert tokenize("HTTPServer categories") == ["http", "server", "category"]


def test_search_ranks_the_best_match_first() -> None:
    index = SearchIndex(["flights and delays", "wine and grapes", "flight delay minutes by day"])
    results = index.search("flight delay minutes")
    assert [position for position, _ in results] == [2, 0]


def test_search_with_no_match_or_no_documents() -> None:
    assert SearchIndex(["wine"]).search("flight") == []
    assert SearchIndex([]).search("flight") == []
