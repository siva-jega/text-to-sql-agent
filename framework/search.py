"""Small keyword search (BM25) that understands names like `ArrDelayMinutes` and `order_id`.

No embeddings and no index files: it works on any warehouse or guide folder straight away.
"""

import math
import re
from collections import Counter
from collections.abc import Sequence

_WORD = re.compile(r"[A-Z]+(?![a-z])|[A-Z]?[a-z]+|\d+(?:\.\d+)?")
_STOP_WORDS = frozenset(
    "a an and are as at be by do for from has have how in is it its many much not of on or per "
    "show that the their there this to was were what when which who with each find list return "
    "all any only must should".split()
)


def _stem(word: str) -> str:
    """Remove common plural endings, so `categories` matches `category`."""
    if len(word) > 4 and word.endswith("ies"):
        return word[:-3] + "y"
    if len(word) > 3 and word.endswith("s") and not word.endswith("ss"):
        return word[:-1]
    return word


def tokenize(text: str) -> list[str]:
    """Split text into lower-case words, breaking up camelCase and snake_case."""
    words = (_stem(word.lower()) for word in _WORD.findall(text))
    return [word for word in words if word not in _STOP_WORDS]


class SearchIndex:
    """Rank a fixed list of documents against a query."""

    def __init__(self, documents: Sequence[str]) -> None:
        self._counts = [Counter(tokenize(document)) for document in documents]
        self._lengths = [sum(counts.values()) for counts in self._counts]
        self._average = sum(self._lengths) / max(len(self._lengths), 1) or 1.0
        self._containing = Counter(word for counts in self._counts for word in counts)

    def search(self, query: str, limit: int = 10) -> list[tuple[int, float]]:
        """Return (document position, score) pairs, best first, leaving out non-matches."""
        words = set(tokenize(query))
        scored: list[tuple[int, float]] = []
        for position, counts in enumerate(self._counts):
            score = sum(self._word_score(word, position, counts) for word in words)
            if score > 0:
                scored.append((position, score))
        scored.sort(key=lambda item: (-item[1], item[0]))
        return scored[:limit]

    def _word_score(self, word: str, position: int, counts: Counter[str]) -> float:
        frequency = counts[word]
        if not frequency:
            return 0.0
        containing = self._containing[word]
        rarity = math.log(1 + (len(self._counts) - containing + 0.5) / (containing + 0.5))
        length_penalty = 0.25 + 0.75 * self._lengths[position] / self._average
        return rarity * frequency * 2.2 / (frequency + 1.2 * length_penalty)
