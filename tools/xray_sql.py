"""Tool that lets the agent X-ray its own query before submitting it."""

from framework.agent import Tool
from framework.guides import load_guides
from framework.xray import Finding, Impact, size, summarize, xray


def _advice(finding: Finding) -> str:
    """Say what the agent should check, if anything."""
    kind, changes = finding.probe.kind, finding.impact == Impact.CHANGES
    if finding.is_unexplained:
        return "CHECK: no wording in the question or guides was found for this. Is it needed?"
    if kind == "filter" and finding.impact == Impact.NONE:
        return "CHECK: removes nothing. Fine if a rule asks for it; otherwise check the value."
    if kind == "filter" and finding.receipt and finding.receipt.source != "question":
        return "CHECK: is this rule about the measure in the question? If not, remove the filter."
    if kind == "join" and changes:
        return "CHECK: unmatched rows matter here. Should they be kept?"
    if kind == "boundary" and changes:
        return "CHECK: rows sit exactly on this limit. Does the rule include them?"
    return "ok"


def xray_sql(query: str, question: str = "") -> str:
    """Report what every clause does to the result and which rule supports it."""
    report = xray(query, question=question, guides=load_guides())
    if report.error:
        return summarize(report)
    lines = [f"{size(report)}. {summarize(report)}"]
    if not report.stable:
        lines.append("CHECK: running it twice gave different answers. Add a full tie-break.")
    for finding in report.findings:
        lines.append(f"[{finding.probe.kind}] {finding.probe.clause}")
        lines.append(f"  if changed: {finding.detail}")
        if finding.receipt:
            lines.append(f"  source: {finding.receipt.label}: {finding.receipt.text[:200]}")
        lines.append(f"  {_advice(finding)}")
    if report.overlooked:
        lines.append("CHECK: these rules are about columns your conditions do not mention:")
        lines += [f"- {rule.citation}: {rule.text}" for rule in report.overlooked]
        guides = sorted({rule.guide for rule in report.overlooked})
        lines.append(f"If you have not read the full rules: read_guide({' or '.join(guides)})")
    if report.skipped:
        lines.append(f"{report.skipped} more clauses were not tested.")
    return "\n".join(lines)


XRAY_SQL = Tool(
    name="xray_sql",
    description=(
        "Test a finished query by changing one clause at a time. Shows which filters do nothing, "
        "which limits matter, which joins drop rows, and which rule supports each clause. "
        "Use it once before submit_answer."
    ),
    parameters={
        "type": "object",
        "properties": {
            "query": {"type": "string", "description": "The query you plan to submit."},
            "question": {"type": "string", "description": "The user's question, word for word."},
        },
        "required": ["query", "question"],
    },
    function=xray_sql,
)
