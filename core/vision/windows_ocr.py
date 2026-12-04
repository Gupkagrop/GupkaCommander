"""Локальные текстовые ориентиры из кадра для визуального планировщика."""

import base64
import json
import os
import subprocess
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory

from core.paths import get_asset_path


def _format_lines(data: object) -> str:
    if not isinstance(data, dict):
        return ""
    width, height, lines = data.get("width"), data.get("height"), data.get("lines")
    if not (isinstance(width, int) and isinstance(height, int) and isinstance(lines, list)):
        return ""
    if width < 2 or height < 2:
        return ""
    labels: list[tuple[str, int, int]] = []
    for line in lines:
        if not isinstance(line, dict) or not isinstance(text := line.get("text"), str):
            continue
        x, y = line.get("x"), line.get("y")
        text = " ".join(text.split())
        if (
            text and isinstance(x, (int, float)) and isinstance(y, (int, float))
            and 0 <= x < width and 0 <= y < height
        ):
            center = round(x * 1000 / (width - 1)), round(y * 1000 / (height - 1))
            labels.append((text[:100], *center))
    counts = Counter(text.casefold() for text, _, _ in labels)
    return "\n".join(
        f"{json.dumps(text, ensure_ascii=False)}: ({x}, {y})"
        for text, x, y in labels[:20] if counts[text.casefold()] == 1
    )


def read_ocr_landmarks(image_b64: str, timeout: float = 1.2) -> str:
    """Возвращает уникальные текстовые ориентиры в шкале кадра 0–1000."""
    system_root = os.environ.get("SystemRoot")
    if os.name != "nt" or not system_root or len(image_b64) > 12_000_000:
        return ""
    powershell = Path(system_root) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    try:
        png = base64.b64decode(image_b64, validate=True)
        if not png.startswith(b"\x89PNG\r\n\x1a\n"):
            return ""
        with TemporaryDirectory(prefix="gupka-ocr-") as temp:
            image = Path(temp) / "frame.png"
            image.write_bytes(png)
            result = subprocess.run(
                [str(powershell), "-NoProfile", "-NonInteractive", "-File",
                 str(get_asset_path("windows_ocr.ps1")), str(image)],
                stdin=subprocess.DEVNULL, capture_output=True, check=True, timeout=timeout,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
        return _format_lines(json.loads(result.stdout))
    except (OSError, ValueError, subprocess.SubprocessError):
        return ""
