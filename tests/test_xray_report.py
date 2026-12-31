"""The command line and the saved page."""

from pathlib import Path

import pytest

from framework.xray import xray
from framework.xray_cli import main
from framework.xray_report import to_html


def test_html_escapes_text_from_queries_and_questions(warehouse: Path) -> None:
    report = xray("SELECT COUNT(*) FROM shop.orders WHERE status <> '<script>x</script>'")
    page = to_html(report, question="<img src=x>")
    assert "<script>" not in page and "<img" not in page
    assert "&lt;script&gt;" in page


def test_cli_prints_and_saves_a_report(
    warehouse: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    rules = tmp_path / "rules"
    rules.mkdir()
    (rules / "shop.md").write_text("# shop\n\n- Skip orders with status 'Cancelled'.\n")
    page = tmp_path / "out" / "report.html"
    query = "SELECT SUM(amount) FROM shop.orders WHERE status <> 'Cancelled'"
    with pytest.raises(SystemExit) as stopped:
        main([query, "--guides", str(rules), "--html", str(page)])
    assert stopped.value.code == 0
    assert "Backed" in capsys.readouterr().out
    assert "shop.md:3" in page.read_text(encoding="utf-8")


@pytest.mark.parametrize("arguments", [["DROP TABLE x"], ["--eval", "hard", "999"]])
def test_cli_fails_with_a_message(
    warehouse: Path, arguments: list[str], capsys: pytest.CaptureFixture[str]
) -> None:
    with pytest.raises(SystemExit) as stopped:
        main(arguments)
    assert stopped.value.code == 1
    assert capsys.readouterr().out.strip()
