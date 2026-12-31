"""Show an X-ray in the terminal, or save it as one self-contained HTML page."""

from html import escape
from textwrap import shorten

from rich.console import Group, RenderableType
from rich.syntax import Syntax
from rich.table import Table
from rich.text import Text

from framework.xray import Finding, Impact, XRay, size, summarize


def verdict(finding: Finding) -> tuple[str, str]:
    """Return a short verdict and its tone: good, warn or quiet."""
    if finding.impact == Impact.UNKNOWN:
        return "Not tested", "quiet"
    if finding.is_unexplained:
        return "Unexplained", "warn"
    if finding.impact == Impact.NONE:
        return "No effect", "quiet"
    if finding.probe.kind == "join":
        return "Keeps rows" if finding.probe.clause.startswith("LEFT") else "Drops rows", "warn"
    if finding.probe.kind == "boundary":
        return "Exact limit matters", "good" if finding.receipt else "warn"
    return ("Backed" if finding.receipt else "Matters"), "good"


_COLORS = {"good": "green", "warn": "yellow", "quiet": "bright_black"}


def to_terminal(report: XRay) -> RenderableType:
    """Build a Rich view of the report."""
    if report.error:
        return Text(summarize(report), style="red")
    table = Table(title="SQL X-ray", title_style="bold", show_lines=True, expand=True)
    table.add_column("Clause", ratio=4, overflow="fold")
    table.add_column("If it were changed", ratio=3)
    table.add_column("Verdict", no_wrap=True)
    table.add_column("Receipt", ratio=4)
    for finding in report.findings:
        name, tone = verdict(finding)
        table.add_row(
            Text(finding.probe.clause, style="cyan"),
            Text(finding.detail),
            Text(name, style=f"bold {_COLORS[tone]}"),
            _receipt_text(finding),
        )
    return Group(
        Syntax(report.query.strip(), "sql", word_wrap=True, background_color="default"),
        Text(),
        table,
        Text(_footer(report)),
    )


def _receipt_text(finding: Finding) -> Text:
    if finding.receipt is None:
        return Text("-", style="bright_black")
    return Text.assemble((finding.receipt.label, "bold"), "\n", finding.receipt.text)


def _footer(report: XRay) -> str:
    lines = [f"{size(report)}. {summarize(report)}"]
    if not report.stable:
        lines.append("Warning: running this query twice gave different answers.")
    if report.skipped:
        lines.append(f"{report.skipped} more clauses were not tested.")
    if report.overlooked:
        lines.append("\nRules this query may have missed:")
        lines += [
            f"  {rule.citation}: {shorten(rule.text, 150, placeholder='...')}"
            for rule in report.overlooked
        ]
    return "\n".join(lines)


_CSS = """
:root{--bg:#fbfaf7;--ink:#1d2433;--soft:#5b6475;--line:#dcd8ce;--good:#1c6b45;--warn:#9a5200;
--bar:#2f5fd0;--code:#f1eee6}
@media(prefers-color-scheme:dark){:root{--bg:#14171d;--ink:#e8e6e0;--soft:#a2a9b6;--line:#313744;
--good:#6fcf9b;--warn:#f0ad5a;--bar:#86a8ff;--code:#1d222b}}
*{box-sizing:border-box}
body{margin:0 auto;max-width:900px;padding:40px 16px 64px;background:var(--bg);color:var(--ink);
font:16px/1.5 system-ui,sans-serif}
h1{font-size:28px;line-height:1.25;margin:0 0 8px;text-wrap:balance}
pre,code{font-family:ui-monospace,Consolas,monospace;font-size:14px}
pre{background:var(--code);padding:16px;overflow-x:auto;white-space:pre-wrap;border-radius:6px}
.soft{color:var(--soft)}.warn{color:var(--warn)}.good{color:var(--good)}.quiet{color:var(--soft)}
article{border-top:1px solid var(--line);padding:20px 0}
article h2{font:600 15px/1.5 ui-monospace,Consolas,monospace;margin:0;overflow-wrap:anywhere}
article p{margin:6px 0 0}
.bar{height:6px;background:var(--code);margin-top:10px;border-radius:3px;overflow:hidden}
.bar i{display:block;height:100%;background:var(--bar)}
blockquote{margin:10px 0 0;padding:0 0 0 14px;border-left:1px solid var(--line)}
"""


def to_html(report: XRay, question: str = "") -> str:
    """Build a page that works offline and can be attached to a ticket or a review."""
    title = question or "SQL X-ray"
    if report.error:
        body = f'<p class="warn">{escape(summarize(report))}</p>'
    else:
        footer = escape(_footer(report)).replace("\n", "<br>")
        body = f'<p class="soft">{footer}</p>' + "".join(map(_article, report.findings))
    return (
        '<!doctype html><html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        f"<title>{escape(title)}</title><style>{_CSS}</style></head><body>"
        f"<h1>{escape(title)}</h1><pre>{escape(report.query.strip())}</pre>{body}</body></html>"
    )


def _article(finding: Finding) -> str:
    name, tone = verdict(finding)
    percent = round(finding.share * 100)
    bar = (
        f'<div class="bar" role="img" aria-label="{percent}% of rows affected">'
        f'<i style="width:{percent}%"></i></div>'
        if finding.impact == Impact.CHANGES
        else ""
    )
    quote = ""
    if finding.receipt:
        quote = (
            f"<blockquote><b>{escape(finding.receipt.label)}</b><br>"
            f"{escape(finding.receipt.text)}</blockquote>"
        )
    return (
        f"<article><h2>{escape(finding.probe.clause)}</h2>"
        f'<p><b class="{tone}">{escape(name)}.</b> '
        f'<span class="soft">{escape(finding.probe.question)}</span> {escape(finding.detail)}</p>'
        f"{bar}{quote}</article>"
    )
