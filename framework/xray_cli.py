#!/usr/bin/env python3
"""X-ray any SQL query from the command line. No model and no API key needed.

Examples:
    uv run xray "SELECT COUNT(*) FROM Airline.L_WEEKDAYS WHERE Code < 8"
    uv run xray --file answer.sql --question "How many flights were late?"
    uv run xray --eval hard 4 --html reports/case4.html
"""

import argparse
import sys
from pathlib import Path

from rich.console import Console

from evaluation.evaluate import load_eval_cases
from framework.database import DatabaseNotReadyError, check_database
from framework.guides import GUIDES_DIR, load_guides
from framework.xray import xray
from framework.xray_report import to_html, to_terminal

EVAL_DIR = GUIDES_DIR.parent


def _parse_args(arguments: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Find out what each clause of a query does.")
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("sql", nargs="?", help="The query to test.")
    source.add_argument("--file", type=Path, help="Read the query from a file.")
    source.add_argument(
        "--eval", nargs=2, metavar=("SPLIT", "N"), help="Use a reference query, e.g. --eval hard 4."
    )
    parser.add_argument("--question", default="", help="The question the query should answer.")
    parser.add_argument("--guides", type=Path, help="Folder with your own markdown rules.")
    parser.add_argument("--html", type=Path, help="Also save the report as a web page.")
    return parser.parse_args(arguments)


def _load_case(split: str, number: str) -> tuple[str, str]:
    """Return the question and reference query of one evaluation case."""
    path = EVAL_DIR / f"evals_{split}.json"
    if not path.is_file():
        raise ValueError(f"There is no {split!r} set. Use easy or hard.")
    cases = load_eval_cases(path)
    if not number.isdigit() or not 1 <= int(number) <= len(cases):
        raise ValueError(f"The {split} set has cases 1 to {len(cases)}.")
    case = cases[int(number) - 1]
    return case.prompt, case.gold_query


def main(arguments: list[str] | None = None) -> None:
    """Run the X-ray and print it. Exits with 1 if the query cannot be tested."""
    args = _parse_args(arguments)
    console = Console()
    try:
        check_database()
        question, query = args.question, args.sql
        if args.eval:
            question, query = _load_case(*args.eval)
        elif args.file:
            query = args.file.read_text(encoding="utf-8-sig")
        if args.guides and not args.guides.is_dir():
            raise ValueError(f"{args.guides} is not a folder.")
    except (DatabaseNotReadyError, OSError, ValueError) as e:
        console.print(str(e), style="red", markup=False)
        sys.exit(1)

    report = xray(query, question=question, guides=load_guides(args.guides))
    if question:
        console.print(question, style="bold", markup=False)
    console.print(to_terminal(report))
    if args.html:
        args.html.parent.mkdir(parents=True, exist_ok=True)
        args.html.write_text(to_html(report, question), encoding="utf-8")
        console.print(f"Saved {args.html}", markup=False)
    sys.exit(1 if report.error else 0)


if __name__ == "__main__":
    main()
