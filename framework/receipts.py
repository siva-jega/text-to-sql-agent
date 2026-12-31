"""Trace a SQL clause back to the words that justify it.

A receipt is a quote from the question or from one business rule. Matching is plain text
matching on the clause's literals and column names, so it is fast and repeatable, but it can miss
a paraphrase. A missing receipt means "look at this", not "this is wrong".
"""

import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from framework.guides import Guide, GuideLibrary, Rule
from framework.search import tokenize

_NUMBER = re.compile(r"\d[\d,]*(?:\.\d+)?")
_DATE = re.compile(r"(\d{4})-\d{2}-\d{2}")
_DISTINCT_WORDS = {"distinct", "unique", "different", "deduplicate", "duplicate"}


@dataclass(frozen=True)
class Receipt:
    """The text that justifies a clause, and where it was found."""

    source: str  # "question", or a citation such as "sales_reporting.md:12".
    text: str
    exact: bool = True  # False when only the column names matched, not a value.

    @property
    def label(self) -> str:
        """The source, marked when the match is weak."""
        return self.source if self.exact else f"{self.source} (loose match)"


def find_receipt(
    kind: str,
    literals: Sequence[str],
    columns: Sequence[str],
    question: str,
    rules: Iterable[Rule],
) -> Receipt | None:
    """Return the best justification for a clause, preferring the user's own words."""
    if kind == "distinct":
        words = _DISTINCT_WORDS & set(re.findall(r"[a-z]+", question.lower()))
        return Receipt("question", question) if words else None
    exact = bool(_telling(literals))
    if _score(literals, columns, question) > 0:
        return Receipt("question", question, exact)
    best: tuple[float, Rule] | None = None
    for rule in rules:
        score = _score(literals, columns, rule.text)
        if score > 0 and (best is None or score > best[0]):
            best = (score, rule)
    return Receipt(best[1].citation, best[1].text, exact) if best else None


def _score(literals: Sequence[str], columns: Sequence[str], text: str) -> float:
    """Say how well a text explains a clause. Zero means it does not."""
    if not text:
        return 0.0
    shares = _column_overlaps(columns, text)
    overlap = max(shares, default=0.0)
    telling = _telling(literals)
    if not telling:
        # Without a value to look for, insist that every column is named in full.
        named = all(_short_parts_are_real(column, text) for column in columns)
        return 1.0 if named and shares and min(shares) == 1.0 else 0.0
    matched = [value for value in telling if _mentions(text, value)]
    if len(matched) < len(telling):
        return 0.0
    has_long_text = any(len(v) > 2 and not _is_number(v) for v in matched)
    if not overlap and not has_long_text:
        return 0.0
    return len(matched) + overlap


def _telling(literals: Sequence[str]) -> list[str]:
    """Leave out 0, 1 and empty text: they appear everywhere, so they prove nothing."""
    return [value for value in literals if value not in ("", "0", "1")]


def _is_number(value: str) -> bool:
    return bool(_NUMBER.fullmatch(value))


def _numbers(text: str) -> set[float]:
    return {float(match.replace(",", "")) for match in _NUMBER.findall(text)}


def _mentions(text: str, literal: str) -> bool:
    value = literal.strip("%")
    if _is_number(value):
        return float(value.replace(",", "")) in _numbers(text)
    if date := _DATE.fullmatch(value):
        return value in text or float(date[1]) in _numbers(text)
    if not value:
        return False
    flags = re.IGNORECASE if len(value) > 2 else re.NOFLAG
    return bool(re.search(rf"(?<!\w){re.escape(value)}(?!\w)", text, flags))


def _column_overlaps(columns: Sequence[str], text: str) -> list[float]:
    """For each column, return the share of its name's words found in the text, from 0 to 1.

    Abbreviations count: `DepTime` matches "departure time".
    """
    words = set(tokenize(text))
    shares: list[float] = []
    for column in columns:
        parts = tokenize(column)
        if parts:
            hits = sum(
                any(w == part or (len(part) >= 3 and w.startswith(part)) for w in words)
                for part in parts
            )
            shares.append(hits / len(parts))
    return shares


def _short_parts_are_real(column: str, text: str) -> bool:
    """Reject `charge_no` matching "charge_dt ... statement_no": "no" alone means nothing."""
    if all(len(part) > 2 for part in tokenize(column)):
        return True
    return bool(re.search(rf"(?<!\w){re.escape(column)}(?!\w)", text, re.I))


def guides_for_schemas(library: GuideLibrary, schemas: Iterable[str]) -> list[Guide]:
    """Pick the guides whose title names one of these schemas."""
    names = [name for name in dict.fromkeys(schemas) if name]
    return [
        guide
        for guide in library.guides
        if any(re.search(rf"(?<!\w){re.escape(n)}(?!\w)", guide.title, re.I) for n in names)
    ]


def relevant_guides(library: GuideLibrary, schemas: Iterable[str], question: str) -> list[Guide]:
    """Pick the guides for the schemas a query uses, or else the best search matches."""
    names = [name for name in dict.fromkeys(schemas) if name]
    return guides_for_schemas(library, names) or library.search(
        " ".join([*names, question]), limit=2
    )


def overlooked_rules(
    rules: Iterable[Rule],
    table_columns: Iterable[str],
    used_columns: Iterable[str],
    cited: Iterable[str],
    limit: int = 5,
) -> list[Rule]:
    """Find rules about columns that the query's tables have but its conditions never mention.

    This is the other half of a receipt: not "why is this clause here?" but "which clause might
    be missing?". A rule is listed only if it names such a column outright.
    """
    unused = {name for name in table_columns} - {name for name in used_columns}
    already = set(cited)
    found = [
        rule
        for rule in rules
        if rule.citation not in already and any(_names_column(rule.text, c) for c in unused)
    ]
    return found[:limit]


def _names_column(text: str, column: str) -> bool:
    """True if the text means this column, and not just an everyday word such as "status"."""
    name = re.escape(column)
    if "_" in column or re.search(r"[a-z][A-Z]", column):
        return bool(re.search(rf"(?<!\w){name}(?!\w)", text, re.I))
    # An ordinary word counts only next to a value: "Cancelled = 0" or "status 'A'".
    return bool(re.search(rf"(?<!\w){name}\s*(?:[=<>]|(?:is |of )?')", text, re.I))
