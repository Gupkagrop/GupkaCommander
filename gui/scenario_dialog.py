"""Просмотр, сохранение и ручной запуск сценариев."""

from __future__ import annotations

import sqlite3
from typing import Any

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
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from core.agent.scenario_store import Scenario, ScenarioStore


class ScenarioDialog(QDialog):
    """Управляет сохранёнными сценариями в пользовательском профиле."""

    def __init__(
        self,
        store: ScenarioStore,
        candidate: tuple[str, list[dict[str, Any]]] | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.store = store
        self.candidate = candidate
        self.selected_scenario: Scenario | None = None
        self.setAttribute(Qt.WidgetAttribute.WA_QuitOnClose, False)
        self.setWindowTitle("Сценарии")
        self.resize(620, 480)
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("Сохранённые сценарии", self))
        self.scenarios = QListWidget(self)
        self.scenarios.setAccessibleName("Сохранённые сценарии")
        self.scenarios.currentItemChanged.connect(self._show_details)
        layout.addWidget(self.scenarios)
        self.details = QTextEdit(self)
        self.details.setAccessibleName("Цель и шаги сценария")
        self.details.setReadOnly(True)
        layout.addWidget(self.details)
        buttons = QHBoxLayout()
        self.save_button = QPushButton("Сохранить задачу", self)
        self.save_button.setEnabled(candidate is not None)
        self.save_button.clicked.connect(self.save_candidate)
        buttons.addWidget(self.save_button)
        self.run_button = QPushButton("Запустить", self)
        self.run_button.clicked.connect(self.run_selected)
        buttons.addWidget(self.run_button)
        self.delete_button = QPushButton("Удалить", self)
        self.delete_button.clicked.connect(self.delete_selected)
        buttons.addWidget(self.delete_button)
        buttons.addStretch(1)
        close = QPushButton("Закрыть", self)
        close.clicked.connect(self.reject)
        buttons.addWidget(close)
        layout.addLayout(buttons)
        self.refresh()

    def refresh(self) -> None:
        """Обновляет список сценариев из хранилища."""
        self.scenarios.clear()
        self.details.clear()
        for scenario in self.store.list():
            item = QListWidgetItem(scenario.name)
            item.setData(Qt.ItemDataRole.UserRole, scenario.id)
            self.scenarios.addItem(item)
        self._show_details()

    def _selected(self) -> Scenario | None:
        item = self.scenarios.currentItem()
        return self.store.get(item.data(Qt.ItemDataRole.UserRole)) if item else None

    def _show_details(self, *_args: object) -> None:
        scenario = self._selected()
        self.run_button.setEnabled(scenario is not None)
        self.delete_button.setEnabled(scenario is not None)
        if scenario is None:
            if self.candidate is None:
                self.details.clear()
            else:
                self.details.setPlainText(f"Последняя подтверждённая задача\n{self.candidate[0]}")
            return
        hints = "\n".join(f"• {hint}" for hint in scenario.hints)
        self.details.setPlainText(
            f"Цель\n{scenario.goal}" + (f"\n\nШаги\n{hints}" if hints else "")
        )

    def save_candidate(self) -> None:
        """Сохраняет подтверждённую задачу под именем пользователя."""
        if self.candidate is None:
            return
        name, accepted = QInputDialog.getText(self, "Сохранить сценарий", "Название сценария")
        if not accepted or not name.strip():
            return
        try:
            self.store.save(name.strip(), *self.candidate)
        except (ValueError, OSError, sqlite3.Error) as exc:
            QMessageBox.warning(self, "Не удалось сохранить", str(exc))
            return
        self.refresh()

    def run_selected(self) -> None:
        """Передаёт выбранный сценарий приложению для нового запуска."""
        scenario = self._selected()
        if scenario is None:
            return
        self.selected_scenario = scenario
        self.accept()

    def delete_selected(self) -> None:
        """Удаляет сценарий после подтверждения пользователя."""
        scenario = self._selected()
        if scenario is None:
            return
        answer = QMessageBox.question(
            self,
            "Удалить сценарий?",
            f"Удалить сценарий «{scenario.name}»?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer == QMessageBox.StandardButton.Yes:
            try:
                self.store.delete(scenario.id)
            except sqlite3.Error as exc:
                QMessageBox.warning(self, "Не удалось удалить", str(exc))
                return
            self.refresh()
