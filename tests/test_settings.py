"""Choosing a model and a server without changing code."""

from pathlib import Path

import pytest

from framework import llm


@pytest.fixture(autouse=True)
def clean_settings(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Ignore the developer's own settings."""
    for name in (llm.API_KEY_ENV_VAR, llm.MODEL_ENV_VAR, llm.BASE_URL_ENV_VAR):
        monkeypatch.delenv(name, raising=False)
    env_file = tmp_path / ".env"
    monkeypatch.setattr(llm, "ENV_FILE", env_file)
    return env_file


def test_defaults_to_openrouter(clean_settings: Path) -> None:
    config = llm.OpenRouterConfig(api_key="k")
    assert (config.model, config.base_url) == (llm.DEFAULT_MODEL, "")
    with pytest.raises(llm.MissingApiKeyError, match="local model"):
        llm.resolve_api_key(None, clean_settings)


def test_local_server_needs_no_key(clean_settings: Path) -> None:
    clean_settings.write_text(
        "\ufeffAGENT_BASE_URL=http://localhost:11434/v1\nAGENT_MODEL=qwen3:8b\n", encoding="utf-8"
    )
    assert llm.resolve_api_key(None, clean_settings) == "local"
    config = llm.OpenRouterConfig(api_key="local")
    assert (config.model, config.base_url) == ("qwen3:8b", "http://localhost:11434/v1")
