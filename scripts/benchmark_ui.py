"""Измеряет открытие SpotlightBar глобальной клавишей на рабочем столе Windows."""

from __future__ import annotations

import ctypes
import json
import math
import sys
import time
from collections.abc import Callable
from pathlib import Path
from typing import override

from PySide6.QtCore import QEvent, QObject, Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from gui.hotkey_manager import VK_SPACE, HotkeyManager
from gui.spotlight_bar import SpotlightBar

_RUNS = 30
_LIMIT_MS = 150.0
_VK_MENU = 0x12
_KEYEVENTF_KEYUP = 0x0002


class _PaintProbe(QObject):
    """Отмечает первый Paint уже показанного окна."""

    timestamp: float | None = None

    @override
    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if self.timestamp is None and event.type() == QEvent.Type.Paint:
            self.timestamp = time.perf_counter()
        return False


def _wait_for(app: QApplication, predicate: Callable[[], bool], timeout: float = 2.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        app.processEvents()
        if predicate():
            return True
        time.sleep(0.001)
    return False


def _press_global_hotkey() -> None:
    """Посылает те же клавиши, которые приходят в нативный слушатель."""
    send_key = ctypes.windll.user32.keybd_event
    send_key(_VK_MENU, 0, 0, 0)
    send_key(VK_SPACE, 0, 0, 0)
    send_key(VK_SPACE, 0, _KEYEVENTF_KEYUP, 0)
    send_key(_VK_MENU, 0, _KEYEVENTF_KEYUP, 0)


def _keyboard_and_task_checks(app: QApplication, bar: SpotlightBar) -> dict[str, bool]:
    QTest.keyClick(bar.search_input, Qt.Key.Key_H, Qt.KeyboardModifier.ControlModifier)
    history_keyboard = _wait_for(app, bar.chat_drawer.is_expanded)
    cancelled: list[bool] = []
    bar.abort_requested.connect(lambda: cancelled.append(True))
    bar.set_task_progress(True, 1, 12, "Проверка панели задачи")
    stop_visible = bar.agent_mini_bar.abort_button.isVisible()
    QTest.keyClick(bar.search_input, Qt.Key.Key_Escape)
    escape = _wait_for(app, lambda: bool(cancelled))
    bar.agent_mini_bar.abort_button.click()
    bar.set_task_progress(False)
    screen = QGuiApplication.screenAt(bar.frameGeometry().center())
    return {
        "history_keyboard": history_keyboard,
        "stop_visible": stop_visible,
        "stop_button_emits": len(cancelled) == 2,
        "escape_emits": escape,
        "within_active_screen": bool(
            screen is not None and screen.availableGeometry().contains(bar.frameGeometry())
        ),
    }


def _measure(
    app: QApplication, bar: SpotlightBar, probe: _PaintProbe, runs: int
) -> tuple[list[float], bool]:
    samples: list[float] = []
    input_focus = True
    bar.hide_bar()
    app.processEvents()
    for index in range(runs):
        probe.timestamp = None
        start = time.perf_counter()
        _press_global_hotkey()
        if not _wait_for(app, lambda: bar.isVisible() and probe.timestamp is not None):
            raise RuntimeError(f"Alt+Space не показал панель в попытке {index + 1}")
        painted_at = probe.timestamp
        if painted_at is None:
            raise RuntimeError("Qt не подтвердил первую отрисовку панели")
        samples.append(round((painted_at - start) * 1_000, 2))
        input_focus = _wait_for(app, bar.search_input.hasFocus, 0.15) and input_focus
        if index < runs - 1:
            bar.hide_bar()
            app.processEvents()
            time.sleep(0.05)
    return samples, input_focus


def run_ui_benchmark(app: QApplication, output_path: Path, *, runs: int = _RUNS) -> int:
    """Проверяет 30 открытий панели и сохраняет замеры и проверки в JSON."""
    output: dict[str, object] = {
        "samples_requested": runs,
        "max_p95_ms": _LIMIT_MS,
        "platform": app.platformName(),
    }
    try:
        if sys.platform != "win32" or app.platformName() != "windows":
            raise RuntimeError("Для измерения нужен интерактивный рабочий стол Windows")
        if runs < 1:
            raise ValueError("Число запусков должно быть положительным")
        output.update(_run_windows(app, runs))
    except (OSError, RuntimeError, ValueError) as exc:
        output.update(error=str(exc), passed=False)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(output, ensure_ascii=False, indent=2) + "\n", "utf-8")
    return 0 if output.get("passed") else 1


def _run_windows(app: QApplication, runs: int) -> dict[str, object]:
    bar = SpotlightBar()
    probe = _PaintProbe(bar)
    bar.installEventFilter(probe)
    hotkeys = HotkeyManager()
    hotkeys.hotkey_pressed.connect(bar.toggle_visibility, Qt.ConnectionType.QueuedConnection)
    try:
        if not hotkeys.start():
            raise RuntimeError("Alt+Space недоступен")
        backend = hotkeys.backend_name
        samples, input_focus = _measure(app, bar, probe, runs)
        checks = _keyboard_and_task_checks(app, bar)
    finally:
        hotkeys.stop()
        bar.close()
    p95 = sorted(samples)[math.ceil(0.95 * len(samples)) - 1]
    checks["input_focus_on_every_open"] = input_focus
    return {
        "hotkey_backend": backend,
        "samples_ms": samples,
        "p95_ms": p95,
        "checks": checks,
        "screen_dpi_scales": [screen.devicePixelRatio() for screen in QGuiApplication.screens()],
        "passed": p95 <= _LIMIT_MS and all(checks.values()),
    }
