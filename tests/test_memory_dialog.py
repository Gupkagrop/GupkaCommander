"""Проверки управления записями памяти через диалог."""

import os
from pathlib import Path
from unittest.mock import Mock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication, QMessageBox

from core.agent.checkpoint_store import CheckpointStore
from core.memory import MemoryManager
from gui.memory_dialog import MemoryDialog


def test_memory_dialog_edits_deletes_and_confirms_reset(tmp_path: Path) -> None:
    app = QApplication.instance() or QApplication([])
    memory = MemoryManager(db_path=tmp_path / "memory.db")
    memory.set_fact("editor", "old", category="work")
    note_id = memory.add_note("old note")
    settings_path = tmp_path / "settings.json"
    settings_path.write_text('{"ui": {"theme": "dark"}}', encoding="utf-8")
    checkpoints = CheckpointStore(tmp_path / "checkpoints.db")
    checkpoint_id = checkpoints.start("Открой Блокнот")
    changed, reset = Mock(), Mock()
    dialog = MemoryDialog(memory, on_changed=changed, on_reset=reset)
    try:
        assert dialog.records.count() == 2
        dialog.records.setCurrentRow(0)
        with patch("gui.memory_dialog.QInputDialog.getMultiLineText", return_value=("new", True)):
            dialog.edit_selected()
        assert memory.list_facts(category="work") == {"editor": "new"}

        dialog.records.setCurrentRow(1)
        with patch(
            "gui.memory_dialog.QInputDialog.getMultiLineText", return_value=("new note", True)
        ):
            dialog.edit_selected()
        assert memory.note_for_deletion(note_id)[0] == "new note"  # type: ignore[index]

        dialog.records.setCurrentRow(0)
        with patch(
            "gui.memory_dialog.QMessageBox.question", return_value=QMessageBox.StandardButton.No
        ):
            dialog.delete_selected()
            dialog.reset_memory()
        assert memory.get_fact("editor") == "new"
        reset.assert_not_called()

        with patch(
            "gui.memory_dialog.QMessageBox.question", return_value=QMessageBox.StandardButton.Yes
        ):
            dialog.delete_selected()
            dialog.reset_memory()
        assert not memory.list_facts() and not memory.list_notes(only_active=False)
        assert settings_path.read_text(encoding="utf-8") == '{"ui": {"theme": "dark"}}'
        checkpoint = checkpoints.latest_unfinished()
        assert checkpoint is not None and checkpoint.run_id == checkpoint_id
        assert changed.call_count == 4
        reset.assert_called_once()
    finally:
        dialog.close()
        memory.close()
        app.processEvents()
