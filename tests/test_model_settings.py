"""Проверки настройки локального сервера моделей."""

import pytest

from core.brain.model_settings import parse_local_model_settings


def test_legacy_defaults_and_ollama_capability() -> None:
    assert parse_local_model_settings({}).source == "bundled"
    cfg = {"models": {"llm": {"source": "ollama", "model": "qwen3:4b", "supports_images": True}}}
    result = parse_local_model_settings(cfg)
    assert result.api_base == "http://127.0.0.1:11434/v1"
    assert result.model == "qwen3:4b" and result.supports_images


@pytest.mark.parametrize(
    "url",
    [
        "http://evil.example:11434/v1",
        "http://user@localhost:11434/v1",
        "http://localhost:bad/v1",
        "http://localhost:11434/v1?x=1",
        "https://localhost:11434/v1",
    ],
)
def test_rejects_nonlocal_or_ambiguous_endpoint(url: str) -> None:
    with pytest.raises(ValueError):
        parse_local_model_settings(
            {"models": {"llm": {"source": "ollama", "model": "x", "api_base": url}}}
        )


def test_ollama_requires_model() -> None:
    with pytest.raises(ValueError):
        parse_local_model_settings({"models": {"llm": {"source": "ollama"}}})


@pytest.mark.parametrize(
    "settings",
    [
        [],
        {"models": {"llm": {"source": []}}},
        {"models": {"llm": {"source": "ollama", "model": 7}}},
    ],
)
def test_malformed_settings_produce_a_validation_error(settings: object) -> None:
    with pytest.raises(ValueError):
        parse_local_model_settings(settings)
