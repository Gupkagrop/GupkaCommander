"""Проверка настроек локального сервера моделей."""

from dataclasses import dataclass
from urllib.parse import urlsplit


@dataclass(frozen=True)
class LocalModelSettings:
    """Выбранный источник локальной модели и параметры подключения."""

    source: str = "bundled"
    api_base: str = "http://127.0.0.1:11434/v1"
    model: str = ""
    supports_images: bool = False
    cloud_model: str = ""
    cloud_supports_images: bool = False
    hybrid_local_source: str = "ollama"
    hybrid_cloud_text: bool = False


def parse_local_model_settings(settings: object) -> LocalModelSettings:
    """Проверяет локальный адрес Ollama и имя выбранной модели."""
    if not isinstance(settings, dict):
        raise ValueError("Настройки модели повреждены.")
    models = settings.get("models", {})
    llm = models.get("llm", {}) if isinstance(models, dict) else {}
    if not isinstance(llm, dict):
        raise ValueError("Настройки модели повреждены.")
    source = llm.get("source", "bundled")
    if not isinstance(source, str) or source not in {"bundled", "ollama", "openrouter", "hybrid"}:
        raise ValueError("Неизвестный источник модели.")
    url = str(llm.get("api_base", "http://127.0.0.1:11434/v1")).strip().rstrip("/")
    raw_model = llm.get("model", "")
    model = raw_model.strip() if isinstance(raw_model, str) else ""
    cloud_model = ""
    if source in {"openrouter", "hybrid"}:
        raw_cloud_model = llm.get("openrouter_model", "")
        cloud_model = raw_cloud_model.strip() if isinstance(raw_cloud_model, str) else ""
        if not cloud_model or len(cloud_model) > 256 or any(ord(char) < 32 for char in cloud_model):
            raise ValueError("Укажите идентификатор модели OpenRouter.")
        if source == "openrouter":
            return LocalModelSettings(
                source, "https://openrouter.ai/api/v1", cloud_model,
                llm.get("openrouter_supports_images") is True,
            )
    hybrid_local_source = llm.get("hybrid_local_source", "ollama")
    if source == "hybrid" and hybrid_local_source not in ("bundled", "ollama"):
        raise ValueError("Выберите встроенную модель или Ollama для комбинированного режима.")
    if source == "ollama" or (source == "hybrid" and hybrid_local_source == "ollama"):
        try:
            parsed = urlsplit(url)
            valid = (
                parsed.scheme == "http"
                and parsed.hostname in {"localhost", "127.0.0.1", "::1"}
                and parsed.username is None and parsed.password is None
                and parsed.port is not None and 1 <= parsed.port <= 65535
                and parsed.path == "/v1" and not parsed.query and not parsed.fragment
            )
        except ValueError:
            valid = False
        if not valid:
            raise ValueError("Укажите локальный HTTP-адрес Ollama с портом и путём /v1.")
        if not model or len(model) > 256 or any(ord(char) < 32 for char in model):
            raise ValueError("Укажите название модели Ollama.")
    return LocalModelSettings(
        source, url, model, llm.get("supports_images") is True,
        cloud_model, llm.get("openrouter_supports_images") is True,
        hybrid_local_source if source == "hybrid" else "ollama",
        source == "hybrid" and llm.get("hybrid_cloud_text") is True,
    )
