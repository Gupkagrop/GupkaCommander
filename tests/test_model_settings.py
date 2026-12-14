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


def test_openrouter_uses_separate_model_and_explicit_image_permission() -> None:
    llm = {"source": "openrouter", "model": "local:1", "openrouter_model": "provider/model"}
    settings = parse_local_model_settings({"models": {"llm": llm}})
    assert settings.model == "provider/model"
    assert settings.api_base == "https://openrouter.ai/api/v1"
    assert not settings.supports_images
    llm["openrouter_supports_images"] = True
    assert parse_local_model_settings({"models": {"llm": llm}}).supports_images
    llm["openrouter_model"] = ""
    with pytest.raises(ValueError):
        parse_local_model_settings({"models": {"llm": llm}})


def test_hybrid_requires_both_models_and_preserves_capabilities() -> None:
    llm = {"source": "hybrid", "model": "local:1", "openrouter_model": "provider/model"}
    settings = parse_local_model_settings({"models": {"llm": llm}})
    assert settings.source == "hybrid"
    assert settings.model == "local:1" and settings.cloud_model == "provider/model"
    assert not settings.supports_images and not settings.cloud_supports_images
    llm["openrouter_supports_images"] = True
    assert parse_local_model_settings({"models": {"llm": llm}}).cloud_supports_images
    for field in ("model", "openrouter_model"):
        missing = dict(llm, **{field: ""})
        with pytest.raises(ValueError):
            parse_local_model_settings({"models": {"llm": missing}})
    with pytest.raises(ValueError):
        parse_local_model_settings({"models": {"llm": dict(llm, api_base="http://remote:80/v1")}})


def test_hybrid_bundled_accepts_missing_ollama_and_rejects_unknown_source() -> None:
    llm = {
        "source": "hybrid", "hybrid_local_source": "bundled",
        "openrouter_model": "provider/model", "api_base": "invalid",
    }
    settings = parse_local_model_settings({"models": {"llm": llm}})
    assert settings.hybrid_local_source == "bundled"
    assert settings.cloud_model == "provider/model"
    llm["hybrid_local_source"] = "unknown"
    with pytest.raises(ValueError):
        parse_local_model_settings({"models": {"llm": llm}})
