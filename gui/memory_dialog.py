"""Просмотр и управление сохранённой памятью пользователя."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from core.memory import MemoryManager


@dataclass(frozen=True)
class _FactRecord:
    key: str
    value: str


@dataclass(frozen=True)
class _NoteRecord:
    note_id: int
    identity: tuple[str, str, str]


class MemoryDialog(QDialog):
    """Показывает факты и заметки и позволяет управлять ими."""

    def __init__(
        self,
        memory: MemoryManager,
        parent: QWidget | None = None,
        *,
        on_changed: Callable[[], None] | None = None,
        on_reset: Callable[[], None] | None = None,
    ) -> None:
        super().__init__(parent)
        self.memory = memory
        self.on_changed = on_changed
        self.on_reset = on_reset
        self.setWindowTitle("Память")
        self.resize(620, 480)
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("Факты и заметки", self))
        self.records = QListWidget(self)
        self.records.setAccessibleName("Факты и заметки")
        layout.addWidget(self.records)
        buttons = QHBoxLayout()
        for label, callback in (
            ("Изменить", self.edit_selected),
            ("Удалить", self.delete_selected),
            ("Сбросить память", self.reset_memory),
        ):
            button = QPushButton(label, self)
            button.clicked.connect(callback)
            buttons.addWidget(button)
        buttons.addStretch(1)
        close_button = QPushButton("Закрыть", self)
        close_button.clicked.connect(self.reject)
        buttons.addWidget(close_button)
        layout.addLayout(buttons)
        self.records.itemDoubleClicked.connect(lambda _item: self.edit_selected())
        self.refresh()

    def refresh(self) -> None:
        """Обновляет список на основании актуальных записей SQLite."""
        self.records.clear()
        for key, value in self.memory.list_facts().items():
            self._add_item(f"Факт: {key} — {value}", _FactRecord(key, value))
        for note in self.memory.list_notes(only_active=False):
            note_id = int(note["id"])
            content = str(note["content"])
            identity = (content, str(note["created_at"]), str(note["updated_at"]))
            status = "выполнена" if note["is_done"] else "активна"
            self._add_item(f"Заметка ({status}): {content}", _NoteRecord(note_id, identity))

    def _add_item(self, label: str, data: _FactRecord | _NoteRecord) -> None:
        item = QListWidgetItem(label)
        item.setData(Qt.ItemDataRole.UserRole, data)
        self.records.addItem(item)

    def _selected(self) -> _FactRecord | _NoteRecord | None:
        item = self.records.currentItem()
        data = item.data(Qt.ItemDataRole.UserRole) if item else None
        return data if isinstance(data, (_FactRecord, _NoteRecord)) else None

    def _changed(self) -> None:
        self.refresh()
        if self.on_changed:
            self.on_changed()

    def edit_selected(self) -> None:
        record = self._selected()
        if not record:
            return
        initial = record.value if isinstance(record, _FactRecord) else record.identity[0]
        value, accepted = QInputDialog.getMultiLineText(self, "Изменить запись", "Текст", initial)
        if not accepted or not value.strip() or value.strip() == initial:
            return
        if isinstance(record, _FactRecord):
            changed = self.memory.edit_fact(record.key, value, expected=record.value)
        else:
            changed = self.memory.edit_note(record.note_id, value, expected=record.identity)
        if not changed:
            QMessageBox.warning(self, "Запись изменилась", "Обновите список и повторите изменение.")
        self._changed()

    def delete_selected(self) -> None:
        record = self._selected()
        if not record:
            return
        description = (
            f"факт «{record.key}»"
            if isinstance(record, _FactRecord)
            else f"заметку «{record.identity[0]}»"
        )
        answer = QMessageBox.question(
            self, "Удалить запись?", f"Удалить {description}?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        if isinstance(record, _FactRecord):
            deleted = self.memory.delete_fact(record.key, expected=record.value)
        else:
            deleted = self.memory.delete_note(record.note_id, expected=record.identity)
        if not deleted:
            QMessageBox.warning(self, "Запись изменилась", "Обновите список и повторите удаление.")
        self._changed()

    def reset_memory(self) -> None:
        message = (
            "Удалить все факты, заметки, историю диалогов, эпизоды задач и резюме памяти?\n\n"
            "Настройки приложения, сохранённые сценарии и контрольные точки задач сохранятся."
        )
        answer = QMessageBox.question(
            self, "Сбросить память?", message,
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        self.memory.reset_personal_context()
        self._changed()
        if self.on_reset:
            self.on_reset()
