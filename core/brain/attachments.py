"""Подготовка локальных вложений для мультимодального запроса OpenRouter."""

from __future__ import annotations

import base64
import json
import time
from dataclasses import dataclass
from pathlib import Path
from urllib.error import URLError
from urllib.request import HTTPRedirectHandler, build_opener

MAX_ATTACHMENT_BYTES = 10 * 1024 * 1024
_FORMATS = {
    ".txt": "text",
    ".pdf": "file",
    ".png": "image",
    ".jpg": "image",
    ".jpeg": "image",
    ".wav": "audio",
    ".mp3": "audio",
}
_catalog: tuple[float, object] | None = None


class AttachmentError(ValueError):
    """Вложение невозможно безопасно подготовить."""


@dataclass(frozen=True, repr=False)
class Attachment:
    name: str
    extension: str
    data: bytes

    @property
    def modality(self) -> str:
        return _FORMATS[self.extension]

    def to_openrouter_part(self) -> dict[str, object]:
        if self.modality == "text":
            return {"type": "text", "text": self.data.decode("utf-8-sig")}
        encoded = base64.b64encode(self.data).decode("ascii")
        if self.modality == "audio":
            return {
                "type": "input_audio",
                "input_audio": {"data": encoded, "format": self.extension[1:]},
            }
        if self.modality == "file":
            return {
                "type": "file",
                "file": {
                    "filename": self.name,
                    "file_data": f"data:application/pdf;base64,{encoded}",
                },
            }
        mime = "image/png" if self.extension == ".png" else "image/jpeg"
        return {"type": "image_url", "image_url": {"url": f"data:{mime};base64,{encoded}"}}


def load_attachment(path: str | Path) -> Attachment:
    """Прочитать только поддерживаемый обычный файл в пределах лимита."""
    source = Path(path)
    extension = source.suffix.lower()
    if extension not in _FORMATS:
        raise AttachmentError("Неподдерживаемый формат вложения")
    try:
        if not source.is_file():
            raise AttachmentError("Вложение не является обычным файлом")
        with source.open("rb") as stream:
            data = stream.read(MAX_ATTACHMENT_BYTES + 1)
    except OSError as exc:
        raise AttachmentError("Не удалось прочитать вложение") from exc
    if not data or len(data) > MAX_ATTACHMENT_BYTES:
        raise AttachmentError("Вложение пустое или превышает ограничение 10 МиБ")
    if extension == ".txt":
        try:
            data.decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            raise AttachmentError("Текстовый файл должен быть в кодировке UTF-8") from exc
    return Attachment(source.name, extension, data)


def model_supports_attachment(model_record: object, attachment: Attachment) -> bool | None:
    """Проверить входную модальность по записи каталога, не угадывая возможности."""
    if not isinstance(model_record, dict):
        return None
    architecture = model_record.get("architecture")
    if not isinstance(architecture, dict):
        return None
    modalities = architecture.get("input_modalities")
    if not isinstance(modalities, list) or not all(isinstance(item, str) for item in modalities):
        return None
    return attachment.modality in modalities


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args: object, **kwargs: object) -> None:
        return None


def openrouter_supports_attachment(model_name: str, attachment: Attachment) -> bool | None:
    """Получить каталог без ключа, не следуя перенаправлениям."""
    global _catalog
    if _catalog is None or time.monotonic() - _catalog[0] > 300:
        try:
            with build_opener(_NoRedirect()).open(
                "https://openrouter.ai/api/v1/models", timeout=8
            ) as response:
                raw = response.read(8 * 1024 * 1024 + 1)
            if len(raw) > 8 * 1024 * 1024:
                return None
            data = json.loads(raw)
        except (OSError, URLError, ValueError):
            return None
        if not isinstance(data, dict) or not isinstance(data.get("data"), list):
            return None
        _catalog = (time.monotonic(), data["data"])
    records = _catalog[1]
    if not isinstance(records, list):
        return None
    for record in records:
        if isinstance(record, dict) and record.get("id") == model_name:
            return model_supports_attachment(record, attachment)
    return None
