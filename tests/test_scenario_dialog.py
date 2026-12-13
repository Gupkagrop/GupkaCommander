"""Проверка управления сценариями через диалог Qt."""

import os
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from core.agent.scenario_store import ScenarioStore
from PySide6.QtWidgets import QApplication, QDialog, QMessageBox

from gui.scenario_dialog import ScenarioDialog


def test_scenario_dialog_save_run_and_delete(tmp_path: Path) -> None:
    app = QApplication.instance() or QApplication([])
    store = ScenarioStore(tmp_path / "scenarios.db")
    dialog = ScenarioDialog(store, ("Открой Блокнот", []))
    try:
        assert dialog.scenarios.count() == 0
        with patch("gui.scenario_dialog.QInputDialog.getText", return_value=("Работа", True)):
            dialog.save_candidate()
        assert dialog.scenarios.count() == 1
        dialog.scenarios.setCurrentRow(0)
        assert "Открой Блокнот" in dialog.details.toPlainText()
        with patch(
            "gui.scenario_dialog.QMessageBox.question", return_value=QMessageBox.StandardButton.No
        ):
            dialog.delete_selected()
        assert dialog.scenarios.count() == 1
        dialog.run_selected()
        assert dialog.result() == QDialog.DialogCode.Accepted
        assert dialog.selected_scenario is not None
        assert dialog.selected_scenario.goal == "Открой Блокнот"
        with patch(
            "gui.scenario_dialog.QMessageBox.question", return_value=QMessageBox.StandardButton.Yes
        ):
            dialog.delete_selected()
        assert not store.list()
    finally:
        dialog.close()
        app.processEvents()
