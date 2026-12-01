"""Потокобезопасный запрос подтверждения в графическом потоке."""

import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field

from PySide6.QtCore import QObject, Qt, QThread, QTimer, Signal, Slot
from PySide6.QtWidgets import QApplication, QMessageBox

from core.consent import ConsentTarget


@dataclass
class _Request:
    target: ConsentTarget
    deadline: float
    done: threading.Event = field(default_factory=threading.Event)
    approved: bool = False
    abandoned: threading.Event = field(default_factory=threading.Event)


class ConsentDialogBridge(QObject):
    """Запрашивает согласие в GUI, прекращая ожидание при отмене или таймауте."""

    requested = Signal(object)

    def __init__(self, cancelled: Callable[[], bool]) -> None:
        super().__init__()
        self._cancelled = cancelled
        self.requested.connect(self._show)

    def confirm(self, target: ConsentTarget, deadline: float) -> bool:
        """Возвращает только своевременное явное подтверждение."""
        if QApplication.instance() is None or self._cancelled() or time.monotonic() >= deadline:
            return False
        request = _Request(target, deadline)
        if QThread.currentThread() == self.thread():
            self._show(request)
        else:
            self.requested.emit(request)
            while not request.done.wait(0.05):
                if self._cancelled() or time.monotonic() >= deadline:
                    request.abandoned.set()
                    return False
        return request.approved and not self._cancelled() and time.monotonic() < deadline

    @Slot(object)
    def _show(self, request: _Request) -> None:
        if request.abandoned.is_set() or self._cancelled() or time.monotonic() >= request.deadline:
            request.done.set()
            return
        dialog = QMessageBox()
        dialog.setWindowTitle("Подтверждение действия")
        dialog.setTextFormat(Qt.TextFormat.PlainText)
        dialog.setText(
            f"{request.target.effect}\n\nЦель: {request.target.target}"
            f"\nДействие: {request.target.action}"
        )
        dialog.setStandardButtons(QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        dialog.setDefaultButton(QMessageBox.StandardButton.No)
        timer = QTimer(dialog)
        timer.setInterval(50)
        timer.timeout.connect(
            lambda: (
                dialog.reject()
                if request.abandoned.is_set()
                or self._cancelled()
                or time.monotonic() >= request.deadline
                else None
            )
        )
        timer.start()
        request.approved = dialog.exec() == QMessageBox.StandardButton.Yes
        request.done.set()
