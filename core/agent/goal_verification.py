"""Проверяемые признаки завершения задачи в актуальном наблюдении."""

from __future__ import annotations

import re
import time
from dataclasses import dataclass
from pathlib import PureWindowsPath
from typing import TYPE_CHECKING, Literal

import win32api  # type: ignore[import-untyped]
import win32con  # type: ignore[import-untyped]
import win32process  # type: ignore[import-untyped]

if TYPE_CHECKING:
    from core.failsafe import FailSafeMonitor
    from core.os_controller import OSController


@dataclass(frozen=True)
class GoalEvidence:
    """Свидетельство, полученное от Windows, UIA или DOM."""

    kind: Literal["window", "uia", "dom", "driver"]
    detail: str


def find_observation_evidence(
    citation: str, observation_lines: tuple[GoalEvidence, ...]
) -> GoalEvidence | None:
    """Сопоставляет дословную цитату планировщика с источником текущего наблюдения."""
    citation = " ".join(citation.split()).strip()
    if len(citation) < 4 or len(citation) > 240:
        return None
    for item in observation_lines:
        if citation.casefold() in " ".join(item.detail.split()).casefold():
            return GoalEvidence(item.kind, citation)
    return None


_DRIVER_CHECK = re.compile(r"\b(?:пров[её]р\w*|провери|нужн\w*\s+ли|есть\s+ли|check)\b", re.I)
_DRIVER_WORD = re.compile(r"\b(?:драйвер\w*|drivers?)\b", re.I)


def is_driver_check(goal: str) -> bool:
    """Распознаёт запрос статуса драйвера без разрешения на его обновление."""
    return bool(_DRIVER_CHECK.search(goal) and _DRIVER_WORD.search(goal))


def _process_image_name(hwnd: int) -> str:
    """Читает имя процесса, которому принадлежит HWND."""
    try:
        _, pid = win32process.GetWindowThreadProcessId(hwnd)
        handle = win32api.OpenProcess(win32con.PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
        try:
            return PureWindowsPath(win32process.GetModuleFileNameEx(handle, 0)).name.casefold()
        finally:
            handle.Close()
    except win32api.error:
        return ""


def find_app_window(os_controller: OSController, executable: str) -> tuple[int, str] | None:
    """Находит видимое окно процесса с указанным именем исполняемого файла."""
    expected = PureWindowsPath(executable).name.casefold()
    if not expected.endswith(".exe"):
        return None
    for hwnd, title in os_controller.list_windows():
        if _process_image_name(hwnd) == expected:
            return (hwnd, title)
    return None


def verify_app_window(
    os_controller: OSController,
    executable: str,
    monitor: FailSafeMonitor,
    timeout: float = 3.0,
) -> GoalEvidence | None:
    """Ждёт появления видимого окна процесса с возможностью немедленной отмены."""
    if not executable.casefold().endswith(".exe"):
        return None
    deadline = time.monotonic() + max(0.0, timeout)
    while True:
        monitor.check_abort()
        match = find_app_window(os_controller, executable)
        if match is not None:
            return GoalEvidence("window", match[1])
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return None
        monitor.abort_event.wait(min(remaining, 0.10))


def driver_status(labels: list[str]) -> GoalEvidence | None:
    """Распознаёт определённые статусы на странице драйверов NVIDIA."""
    labels_by_key = {" ".join(label.lower().split()): label for label in labels}
    installed = next(
        (raw for key, raw in labels_by_key.items() if key.startswith("установлено - драйвер")),
        "",
    )
    if installed and "обновлено" in labels_by_key and "переустановить" in labels_by_key:
        return GoalEvidence("driver", f"Установлен актуальный драйвер. NVIDIA App: {installed}")
    verbs = (
        "download",
        "install",
        "скачать",
        "загрузить",
        "установить",
        "update available",
        "доступно обновление",
        "доступен новый драйвер",
    )
    current_prefixes = (
        "you have the latest",
        "your driver is up to date",
        "you have the most recent",
        "у вас установлена последняя версия",
        "установлен новейший драйвер",
        "установлена последняя версия драйвера",
        "драйвер обновлён до последней",
    )
    for key, raw in labels_by_key.items():
        if key in verbs:
            return GoalEvidence("driver", f"Доступно обновление драйвера (NVIDIA App: «{raw}»).")
        if key.startswith(current_prefixes):
            return GoalEvidence("driver", f"Установлен актуальный драйвер (NVIDIA App: «{raw}»).")
    return None
