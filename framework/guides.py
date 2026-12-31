"""Load business-rule guides from markdown files and split them into citable rules."""

import re
from dataclasses import dataclass
from functools import cached_property, lru_cache
from pathlib import Path

from framework.search import SearchIndex

GUIDES_DIR = Path(__file__).parent.parent / "evaluation" / "data" / "guides"

_HEADING = re.compile(r"^#{1,6}\s+(.*)")
_BULLET = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+(.*)")


@dataclass(frozen=True)
class Rule:
    """One bullet point or paragraph, with enough detail to find it in the file."""

    guide: str
    section: str
    line: int
    text: str

    @property
    def citation(self) -> str:
        """Where the rule is, such as `sales_reporting.md:12`."""
        return f"{self.guide}.md:{self.line}"


@dataclass(frozen=True)
class Guide:
    """One markdown file."""

    name: str
    title: str
    text: str
    rules: tuple[Rule, ...]


def parse_guide(name: str, text: str) -> Guide:
    """Split markdown into rules. Wrapped lines are joined to the rule they belong to."""
    title, section = name, ""
    found: list[tuple[str, int, list[str]]] = []
    open_rule = False
    for number, line in enumerate(text.splitlines(), start=1):
        if heading := _HEADING.match(line):
            if line.startswith("# "):
                title = heading[1].strip()
            else:
                section = heading[1].strip()
            open_rule = False
        elif not line.strip():
            open_rule = False
        elif bullet := _BULLET.match(line):
            found.append((section, number, [bullet[1]]))
            open_rule = True
        elif open_rule:
            found[-1][2].append(line.strip())
        else:
            found.append((section, number, [line.strip()]))
            open_rule = True
    rules = tuple(
        Rule(name, section, line, " ".join(parts).replace("**", ""))
        for section, line, parts in found
    )
    return Guide(name, title, text, rules)


class GuideLibrary:
    """All guides in a folder, with search."""

    def __init__(self, guides: list[Guide]) -> None:
        self.guides = guides

    @cached_property
    def _index(self) -> SearchIndex:
        return SearchIndex([f"{g.title} {g.title} {g.name} {g.text}" for g in self.guides])

    def search(self, query: str, limit: int = 3) -> list[Guide]:
        """Find the guides that best match a question, schema or table name."""
        return [self.guides[position] for position, _ in self._index.search(query, limit)]

    def find(self, name: str) -> Guide | None:
        """Look up a guide by file name, with or without `.md`."""
        wanted = name.strip().lower().removesuffix(".md")
        return next((g for g in self.guides if g.name.lower() == wanted), None)


def load_guides(folder: Path | None = None) -> GuideLibrary:
    """Read every markdown file in a folder. The result is cached per folder."""
    return _load_guides(folder or GUIDES_DIR)


@lru_cache(maxsize=4)
def _load_guides(folder: Path) -> GuideLibrary:
    return GuideLibrary(
        [parse_guide(p.stem, p.read_text(encoding="utf-8")) for p in sorted(folder.glob("*.md"))]
    )
