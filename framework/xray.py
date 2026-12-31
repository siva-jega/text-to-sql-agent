"""X-ray a SQL answer: find out what each clause does to the result, and where it came from.

For every filter, boundary, join, CASE branch and DISTINCT, the X-ray makes a copy of the query
with only that part changed, runs it, and compares the two results. No model is involved.

- The *impact* says whether the clause matters: "without this filter, 12 of 14 rows differ".
- The *receipt* says why it is there: the words in the question or the business rule behind it.
- *Overlooked* rules mention a column of these tables that no clause deals with.
"""

import math
from collections import Counter
from collections.abc import Callable, Iterator, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field, replace
from decimal import Decimal
from enum import StrEnum

import polars as pl
import sqlglot
from sqlglot import exp

from framework.catalog import load_catalog
from framework.database import QueryExecutionResult, execute_query, validate_query
from framework.guides import GuideLibrary, Rule
from framework.receipts import Receipt, find_receipt, overlooked_rules, relevant_guides

DIALECT = "duckdb"
MAX_PROBES = 30
PROBE_TIMEOUT = 10.0
_WORKERS = 4

type Rows = Counter[tuple[object, ...]]


class Impact(StrEnum):
    """What happened to the answer when one clause was changed."""

    CHANGES = "changes the answer"
    NONE = "no effect"
    UNKNOWN = "could not test"


@dataclass(frozen=True)
class Probe:
    """One small change to the query."""

    kind: str
    clause: str
    question: str  # What the change tests, in plain words.
    sql: str
    literals: tuple[str, ...] = ()
    columns: tuple[str, ...] = ()


@dataclass(frozen=True)
class Finding:
    """The outcome of one probe."""

    probe: Probe
    impact: Impact
    detail: str
    share: float = 0.0  # Part of the original rows that changed or disappeared, 0 to 1.
    receipt: Receipt | None = None

    @property
    def is_unexplained(self) -> bool:
        """True for a condition that changes the answer without a known reason."""
        return (
            self.impact == Impact.CHANGES
            and self.probe.kind in ("filter", "case")
            and self.receipt is None
        )


@dataclass(frozen=True)
class XRay:
    """Everything learned about one query."""

    query: str
    rows: int = 0
    columns: int = 0
    findings: list[Finding] = field(default_factory=list)
    overlooked: list[Rule] = field(default_factory=list)  # Rules the query may have missed.
    skipped: int = 0
    stable: bool = True
    error: str | None = None

    def count(self, impact: Impact) -> int:
        """Count the findings with this impact."""
        return sum(finding.impact == impact for finding in self.findings)


def xray(
    query: str,
    question: str = "",
    guides: GuideLibrary | None = None,
    max_probes: int = MAX_PROBES,
    timeout: float = PROBE_TIMEOUT,
) -> XRay:
    """Run every probe against the database and report what each clause does.

    Pass the question and the guides to also get a receipt for each clause.
    """
    validation = validate_query(query)
    if not validation.is_valid:
        return XRay(query, error=validation.error_message)
    tree = sqlglot.parse_one(query, read=DIALECT)
    probes = list(make_probes(tree))
    selected = probes[:max_probes]

    # The control is the same query printed by SQLGlot. If it disagrees with the original, the
    # answer is not repeatable and differences between probes would mean nothing.
    statements = [query, tree.sql(DIALECT), *(probe.sql for probe in selected)]
    with ThreadPoolExecutor(_WORKERS) as pool:
        results = list(pool.map(lambda sql: execute_query(sql, timeout), statements))

    original, control, *outcomes = results
    if original.dataframe is None:
        return XRay(query, error=original.error_message)
    before = _rows(original.dataframe)
    stable = control.dataframe is not None and _rows(control.dataframe) == before
    tables = list(tree.find_all(exp.Table))
    chosen = relevant_guides(guides, [table.db for table in tables], question) if guides else []
    rules = [rule for guide in chosen for rule in guide.rules]
    findings = [
        _with_receipt(_compare(probe, original.dataframe, before, outcome), question, rules)
        for probe, outcome in zip(selected, outcomes, strict=True)
    ]
    return XRay(
        query=query,
        rows=original.dataframe.height,
        columns=original.dataframe.width,
        findings=findings,
        overlooked=_overlooked(tables, probes, findings, rules) if rules else [],
        skipped=len(probes) - len(selected),
        stable=stable,
    )


def _overlooked(
    tables: list[exp.Table], probes: list[Probe], findings: list[Finding], rules: list[Rule]
) -> list[Rule]:
    catalog = load_catalog()
    known = [catalog.find(f"{table.db}.{table.name}") for table in tables if table.db]
    return overlooked_rules(
        rules,
        table_columns=[column.name for table in known if table for column in table.columns],
        used_columns=[name for probe in probes for name in probe.columns],
        cited=[finding.receipt.source for finding in findings if finding.receipt],
    )


def _with_receipt(finding: Finding, question: str, rules: list[Rule]) -> Finding:
    probe = finding.probe
    if probe.kind == "join":  # Joins follow the schema, not a rule.
        return finding
    receipt = find_receipt(probe.kind, probe.literals, probe.columns, question, rules)
    return replace(finding, receipt=receipt)


# --- Making probes ---------------------------------------------------------------------------


def make_probes(tree: exp.Expression) -> Iterator[Probe]:
    """Create one changed copy of the query for every clause worth testing."""
    seen: set[str] = set()
    for makers in (_filters, _joins, _cases, _distincts, _boundaries):
        for probe in makers(tree):
            if probe.sql not in seen:
                seen.add(probe.sql)
                yield probe


def _probe(
    tree: exp.Expression,
    target: exp.Expression,
    kind: str,
    question: str,
    change: Callable[[exp.Expression], None],
) -> Probe:
    """Apply `change` to the copy of `target` inside a copy of the whole query."""
    position = next(i for i, node in enumerate(tree.walk()) if node is target)
    changed = tree.copy()
    twin = next(node for i, node in enumerate(changed.walk()) if i == position)
    change(twin)
    return Probe(
        kind=kind,
        clause=_readable(target),
        question=question,
        sql=changed.sql(DIALECT),
        literals=tuple(dict.fromkeys(n.name for n in target.find_all(exp.Literal))),
        columns=tuple(dict.fromkeys(n.name for n in target.find_all(exp.Column))),
    )


def _readable(node: exp.Expression) -> str:
    """Print a clause the way people write it: SQLGlot turns IS NOT NULL into NOT ... IS NULL."""
    if isinstance(node, exp.Not) and isinstance(node.this, exp.Is):
        return f"{node.this.this.sql(DIALECT)} IS NOT {node.this.expression.sql(DIALECT)}"
    return node.sql(DIALECT)


def _conditions(node: exp.Expression) -> Iterator[exp.Expression]:
    """Split `a AND (b AND c)` into a, b and c."""
    inner = node.unnest()
    if isinstance(inner, exp.And):
        yield from _conditions(inner.left)
        yield from _conditions(inner.right)
    else:
        yield node


def _remove_condition(node: exp.Expression) -> None:
    """Drop one condition, and the whole clause if it was the only one."""
    parent = node.parent
    if isinstance(parent, (exp.Where, exp.Having, exp.Qualify)) and not isinstance(
        parent.parent, exp.Filter
    ):
        parent.pop()  # QUALIFY TRUE is not valid SQL, so replacing is not enough.
    else:
        node.replace(exp.true())


def _filters(tree: exp.Expression) -> Iterator[Probe]:
    for clause in tree.find_all(exp.Where, exp.Having, exp.Qualify):
        for condition in _conditions(clause.this):
            yield _probe(
                tree, condition, "filter", "What if this filter were removed?", _remove_condition
            )
    for join in tree.find_all(exp.Join):
        on = join.args.get("on")
        for condition in _conditions(on) if on else ():
            if condition.find(exp.Literal):  # Leave the actual join keys alone.
                yield _probe(
                    tree,
                    condition,
                    "filter",
                    "What if this join condition were removed?",
                    _remove_condition,
                )


def _joins(tree: exp.Expression) -> Iterator[Probe]:
    def to_left(node: exp.Expression) -> None:
        node.set("side", "LEFT")
        node.set("kind", None)

    def to_inner(node: exp.Expression) -> None:
        node.set("side", None)

    for join in tree.find_all(exp.Join):
        if not (join.args.get("on") or join.args.get("using")):
            continue
        if join.side == "LEFT" and join.kind in ("", "OUTER"):
            question = "Does this LEFT JOIN keep rows that have no match?"
            yield _probe(tree, join, "join", question, to_inner)
        elif not join.side and join.kind in ("", "INNER"):
            question = "Does this join silently drop rows that have no match?"
            yield _probe(tree, join, "join", question, to_left)


def _cases(tree: exp.Expression) -> Iterator[Probe]:
    def drop_branch(node: exp.Expression) -> None:
        # The same CASE often appears in SELECT and GROUP BY, and both must stay in step.
        original = node.parent
        for case in [c for c in node.root().find_all(exp.Case) if c == original]:
            branches = [branch for branch in case.args["ifs"] if branch != node]
            if branches:
                case.set("ifs", [branch.copy() for branch in branches])
            else:
                case.replace((case.args.get("default") or exp.null()).copy())

    for case in tree.find_all(exp.Case):
        for branch in case.args["ifs"]:
            yield _probe(tree, branch, "case", "What if this case were not special?", drop_branch)


def _distincts(tree: exp.Expression) -> Iterator[Probe]:
    def drop_from_count(node: exp.Expression) -> None:
        node.set("this", node.this.expressions[0])

    for count in tree.find_all(exp.Count):
        if isinstance(count.this, exp.Distinct) and len(count.this.expressions) == 1:
            question = "Does counting DISTINCT values matter?"
            yield _probe(tree, count, "distinct", question, drop_from_count)

    def drop_distinct(node: exp.Expression) -> None:
        node.pop()

    for select in tree.find_all(exp.Select):
        distinct = select.args.get("distinct")
        if distinct and not distinct.args.get("on"):
            question = "Are there duplicate rows to remove?"
            yield _probe(tree, distinct, "distinct", question, drop_distinct)


_FLIPPED: dict[type[exp.Expression], type[exp.Expression]] = {
    exp.LT: exp.LTE,
    exp.LTE: exp.LT,
    exp.GT: exp.GTE,
    exp.GTE: exp.GT,
}


def _boundaries(tree: exp.Expression) -> Iterator[Probe]:
    def flip(node: exp.Expression) -> None:
        node.replace(_FLIPPED[type(node)](this=node.this, expression=node.expression))

    for node in tree.find_all(*_FLIPPED):
        if node.find(exp.Literal):
            question = "Is anything exactly on this limit?"
            yield _probe(tree, node, "boundary", question, flip)


# --- Comparing results -----------------------------------------------------------------------


def _cell(value: object) -> object:
    """Make cells comparable. Tiny float differences come from parallel sums, not from logic."""
    if isinstance(value, bool) or value is None:
        return value
    if isinstance(value, (int, float, Decimal)):
        number = float(value)
        return f"{number:.9g}" if math.isfinite(number) else str(number)
    return repr(value)


def _rows(frame: pl.DataFrame) -> Rows:
    return Counter(tuple(_cell(value) for value in row) for row in frame.iter_rows())


def _compare(
    probe: Probe, original: pl.DataFrame, before: Rows, outcome: QueryExecutionResult
) -> Finding:
    if outcome.dataframe is None:
        return Finding(probe, Impact.UNKNOWN, outcome.error_message or "The changed query failed.")
    after = _rows(outcome.dataframe)
    if after == before:
        return Finding(probe, Impact.NONE, "The answer stays exactly the same.")
    if original.shape == (1, 1) and outcome.dataframe.shape == (1, 1):
        old, new = original.item(), outcome.dataframe.item()
        texts = [_show(old), _show(new)]
        if texts[0] == texts[1]:  # Too close to tell apart when rounded.
            texts = [str(old), str(new)]
        return Finding(probe, Impact.CHANGES, f"{texts[0]} becomes {texts[1]}.", 1.0)

    lost = (before - after).total()
    added = after.total() - before.total()
    total = before.total()
    detail = f"{lost} of {total} rows change or disappear"
    if added:
        detail += f"; the row count goes from {total} to {after.total()}"
    return Finding(probe, Impact.CHANGES, detail + ".", lost / total if total else 1.0)


def _show(value: object) -> str:
    if isinstance(value, (float, Decimal)):
        return f"{float(value):,.6g}"
    return f"{value:,}" if isinstance(value, int) else str(value)


def size(report: XRay) -> str:
    """Describe the size of the result, such as "1 row, 2 columns"."""
    rows = "row" if report.rows == 1 else "rows"
    columns = "column" if report.columns == 1 else "columns"
    return f"{report.rows:,} {rows}, {report.columns} {columns}"


def summarize(report: XRay) -> str:
    """Describe the whole report in one sentence."""
    if report.error:
        return f"The query could not be X-rayed: {report.error}"
    total: Sequence[Finding] = report.findings
    text = (
        f"{report.count(Impact.CHANGES)} of {len(total)} tested clauses change the answer, "
        f"{report.count(Impact.NONE)} made no difference"
    )
    if unknown := report.count(Impact.UNKNOWN):
        text += f", {unknown} could not be tested"
    return text + "."
