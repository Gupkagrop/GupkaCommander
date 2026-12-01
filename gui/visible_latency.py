"""Измерение первого появления текста ответа при отрисовке Qt."""

from collections.abc import Callable
from typing import override

from PySide6.QtCore import QEvent, QObject, QTimer
from PySide6.QtWidgets import QWidget


class FirstVisibleResponse(QObject):
    """Однократно отмечает отрисовку видимого виджета с текстом ответа."""

    def __init__(self, parent: QObject, callback: Callable[[], None]) -> None:
        super().__init__(parent)
        self._callback = callback
        self._marked = False

    def watch(self, widget: QWidget) -> None:
        if not self._marked:
            widget.installEventFilter(self)
            widget.update()

    @override
    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if (
            not self._marked
            and event.type() == QEvent.Type.Paint
            and isinstance(watched, QWidget)
            and watched.isVisible()
            and not watched.visibleRegion().isEmpty()
        ):
            self._marked = True
            watched.removeEventFilter(self)
            QTimer.singleShot(0, self._callback)
        return False
