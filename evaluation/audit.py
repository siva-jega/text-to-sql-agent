#!/usr/bin/env python3
"""Audit a question set: which business rules do its reference queries really test?

A reference query may contain a filter that removes nothing from today's data. An agent that
forgets that rule still passes, so the question does not test it. This script X-rays every
reference query and reports such blind spots, plus "rule coverage": how many rules are cited by
at least one clause that changes an answer.

The agent never sees this output. It is for people who write or judge evaluation sets.

Usage:
    uv run audit
    uv run audit --split easy --json reports/audit.json
"""

import argparse
import json
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from rich.console import Console
from rich.table import Table

from evaluation.evaluate import EvalCase, load_eval_cases
from framework.guides import GUIDES_DIR, GuideLibrary, load_guides
from framework.xray import Finding, Impact, XRay, xray

KIND_LABELS = {
    "filter": "Filters",
    "boundary": "Exact limits (< or <=)",
    "join": "Joins",
    "case": "CASE branches",
    "distinct": "DISTINCT",
}


@dataclass(frozen=True)
class Audit:
    """X-rays of a whole question set."""

    cases: list[EvalCase]
    reports: list[XRay]
    library: GuideLibrary

    def findings(self) -> list[Finding]:
        """All findings of all queries."""
        return [finding for report in self.reports for finding in report.findings]

    def by_kind(self) -> dict[str, Counter[Impact]]:
        """Count impacts for each kind of clause."""
        counts: dict[str, Counter[Impact]] = {kind: Counter() for kind in KIND_LABELS}
        for finding in self.findings():
            counts[finding.probe.kind][finding.impact] += 1
        return counts

    def tested_rules(self) -> set[str]:
        """Citations of rules behind at least one clause that changes an answer."""
        return {
            finding.receipt.source
            for finding in self.findings()
            if finding.receipt
            and finding.receipt.exact
            and finding.receipt.source != "question"
            and finding.impact == Impact.CHANGES
        }

    def blind_spots(self) -> list[tuple[int, Finding]]:
        """Filters backed by a rule that make no difference, with their 1-based case number."""
        return [
            (number, finding)
            for number, report in enumerate(self.reports, start=1)
            for finding in report.findings
            if finding.probe.kind == "filter"
            and finding.impact == Impact.NONE
            and finding.receipt
            and finding.receipt.source != "question"
        ]


def run_audit(cases: Sequence[EvalCase], library: GuideLibrary) -> Audit:
    """X-ray every reference query."""
    reports = [xray(case.gold_query, question=case.prompt, guides=library) for case in cases]
    return Audit(list(cases), reports, library)


def to_dict(audit: Audit) -> dict[str, object]:
    """Summarize an audit as plain data."""
    return {
        "queries": len(audit.reports),
        "failed": sum(report.error is not None for report in audit.reports),
        "clauses": {
            kind: {"changes": counts[Impact.CHANGES], "no_effect": counts[Impact.NONE]}
            for kind, counts in audit.by_kind().items()
        },
        "rules": sum(len(guide.rules) for guide in audit.library.guides),
        "rules_tested": sorted(audit.tested_rules()),
        "blind_spots": [
            {"case": n, "clause": f.probe.clause, "rule": f.receipt.source if f.receipt else ""}
            for n, f in audit.blind_spots()
        ],
    }


def print_audit(audit: Audit, console: Console, examples: int = 10) -> None:
    """Print the summary and some blind spots."""
    table = Table(title=f"What {len(audit.reports)} reference queries really test")
    table.add_column("Kind of clause")
    table.add_column("Changes the answer", justify="right")
    table.add_column("No effect", justify="right")
    for kind, counts in audit.by_kind().items():
        table.add_row(KIND_LABELS[kind], str(counts[Impact.CHANGES]), str(counts[Impact.NONE]))
    console.print(table)

    tested = len(audit.tested_rules())
    total = sum(len(guide.rules) for guide in audit.library.guides)
    console.print(f"\nRule coverage: {tested} of {total} written rules change at least one answer.")

    spots = audit.blind_spots()
    console.print(f"Blind spots: {len(spots)} filters follow a rule but change nothing.")
    for number, finding in spots[:examples]:
        source = finding.receipt.label if finding.receipt else ""
        console.print(f"  case {number}: {finding.probe.clause}  [{source}]", markup=False)
    if len(spots) > examples:
        console.print(f"  ... and {len(spots) - examples} more (use --json to save all)")


def main() -> None:
    """Run the audit from the command line."""
    parser = argparse.ArgumentParser(description="Find out what a question set really tests.")
    parser.add_argument("--split", choices=("easy", "hard"), default="hard")
    parser.add_argument("--json", type=Path, help="Save the full result to this file.")
    args = parser.parse_args()

    console = Console()
    cases = load_eval_cases(GUIDES_DIR.parent / f"evals_{args.split}.json")
    with console.status(f"Testing every clause of {len(cases)} queries..."):
        audit = run_audit(cases, load_guides())
    print_audit(audit, console)
    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps(to_dict(audit), indent=2), encoding="utf-8")
        console.print(f"Saved {args.json}", markup=False)


if __name__ == "__main__":
    main()
