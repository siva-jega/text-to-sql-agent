"""REPL commands that do not need a model."""

from pathlib import Path

from rich.console import Console

from interactive import show_xray


def test_xray_command_explains_the_last_answer(warehouse: Path) -> None:
    console = Console(record=True, width=120)
    show_xray(None, console)
    show_xray(("Orders over 20?", "SELECT COUNT(*) FROM shop.orders WHERE amount > 20"), console)
    text = console.export_text()
    assert "Ask a question first" in text
    assert "2 becomes 5." in text
