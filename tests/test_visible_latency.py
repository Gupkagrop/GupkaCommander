"""Проверки измерения фактической отрисовки ответа."""

import os
import subprocess
import sys
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication, QLabel

from gui.visible_latency import FirstVisibleResponse


def check_first_visible_response_requires_paint_and_is_recorded_once() -> None:
    app = QApplication.instance() or QApplication([])
    label = QLabel("Ответ")
    seen: list[str] = []
    monitor = FirstVisibleResponse(label, lambda: seen.append("task-a"))
    monitor.watch(label)
    app.processEvents()
    assert seen == []
    label.show()
    for _ in range(4):
        app.processEvents()
    assert seen == ["task-a"]
    label.update()
    for _ in range(4):
        app.processEvents()
    assert seen == ["task-a"]
    label.close()


def check_hidden_responses_keep_their_own_task_callback() -> None:
    app = QApplication.instance() or QApplication([])
    first, second = QLabel("Первый"), QLabel("Второй")
    seen: list[str] = []
    FirstVisibleResponse(first, lambda: seen.append("first")).watch(first)
    FirstVisibleResponse(second, lambda: seen.append("second")).watch(second)
    second.show()
    for _ in range(4):
        app.processEvents()
    assert seen == ["second"]
    first.show()
    for _ in range(4):
        app.processEvents()
    assert seen == ["second", "first"]
    first.close()
    second.close()


def check_new_messages_keep_tail_visible_but_respect_manual_scrolling() -> None:
    from PySide6.QtTest import QTest

    from gui.chat_drawer import ChatDrawer

    app = QApplication.instance() or QApplication([])
    drawer = ChatDrawer()
    drawer.resize(420, 250)
    drawer.show()
    drawer.toggle(expand=True)
    for number in range(12):
        drawer.add_message("assistant", f"Ответ {number}: " + "текст " * 20)
    QTest.qWait(500)
    app.processEvents()
    bar = drawer._scroll_area.verticalScrollBar()
    bar.setValue(bar.maximum())
    drawer.add_message("assistant", "Новый ответ " * 20)
    QTest.qWait(250)
    assert bar.value() == bar.maximum()
    bar.setValue(0)
    drawer.add_message("assistant", "Еще ответ " * 20)
    QTest.qWait(250)
    assert bar.value() == 0
    drawer.close()


def check_streamed_text_is_measured_on_viewport_paint() -> None:
    from PySide6.QtTest import QTest

    from gui.chat_drawer import MessageCard

    app = QApplication.instance() or QApplication([])
    card = MessageCard("assistant", "", status="running")
    seen: list[bool] = []
    monitor = FirstVisibleResponse(card, lambda: seen.append(True))

    def watch_text() -> None:
        if card._stream_view is not None:
            monitor.watch(card._stream_view.viewport())

    card.content_resized.connect(watch_text)
    card.resize(400, 180)
    card.show()
    card.append_stream_text("Первый текст")
    QTest.qWait(150)
    app.processEvents()
    assert seen == [True]
    card.close()

@pytest.mark.parametrize(
    "check",
    [
        check_first_visible_response_requires_paint_and_is_recorded_once,
        check_hidden_responses_keep_their_own_task_callback,
        check_new_messages_keep_tail_visible_but_respect_manual_scrolling,
        check_streamed_text_is_measured_on_viewport_paint,
    ],
    ids=lambda check: check.__name__,
)
def test_visible_latency_in_isolated_qt_process(check: object) -> None:
    result = subprocess.run(
        [sys.executable, str(Path(__file__)), getattr(check, "__name__")],
        env=dict(os.environ, PYTHONPATH=str(Path(__file__).resolve().parents[1])),
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr


if __name__ == "__main__":
    globals()[sys.argv[1]]()
