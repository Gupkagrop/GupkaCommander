import os
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from PySide6.QtWidgets import QApplication, QMessageBox

from core.agent.checkpoint_store import CheckpointStore
from core.agent.react_loop import ReActEngine
from core.agent.scenario_store import ScenarioStore
from core.memory import MemoryManager
from gui.memory_dialog import MemoryDialog

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def test_facts_survive_reopening(tmp_path: Path) -> None:
    path = tmp_path / "memory.db"
    with MemoryManager(db_path=path) as memory:
        memory.set_fact("город", "Казань")
    with MemoryManager(db_path=path) as memory:
        assert memory.get_fact("город") == "Казань"


def test_updated_preference_replaces_previous_value(tmp_path: Path) -> None:
    with MemoryManager(db_path=tmp_path / "memory.db") as memory:
        memory.set_fact("язык", "английский")
        memory.set_fact("язык", "русский")
        assert memory.get_fact("язык") == "русский"
        assert memory.list_facts() == {"язык": "русский"}


def test_stale_fact_edit_preserves_newer_value(tmp_path: Path) -> None:
    with MemoryManager(db_path=tmp_path / "memory.db") as memory:
        memory.set_fact("город", "Пермь")
        assert not memory.edit_fact("город", "Казань", expected="Москва")
        assert memory.get_fact("город") == "Пермь"


def test_stale_fact_deletion_preserves_newer_value(tmp_path: Path) -> None:
    with MemoryManager(db_path=tmp_path / "memory.db") as memory:
        memory.set_fact("город", "Пермь")
        assert not memory.delete_fact("город", expected="Москва")
        assert memory.get_fact("город") == "Пермь"


def test_notes_remain_searchable_after_restart(tmp_path: Path) -> None:
    path = tmp_path / "memory.db"
    with MemoryManager(db_path=path) as memory:
        note_id = memory.add_note("Позвонить инженеру")
    with MemoryManager(db_path=path) as memory:
        assert [n["id"] for n in memory.list_notes(query="инженеру")] == [note_id]


def test_completed_note_disappears_from_active_list(tmp_path: Path) -> None:
    with MemoryManager(db_path=tmp_path / "memory.db") as memory:
        note_id = memory.add_note("Проверить окно")
        assert memory.complete_note(note_id)
        assert memory.list_notes() == []
        assert [n["id"] for n in memory.list_notes(only_active=False)] == [note_id]


def test_dialog_edit_persists_after_reopening(tmp_path: Path) -> None:
    app = QApplication.instance() or QApplication([])
    path = tmp_path / "memory.db"
    with MemoryManager(db_path=path) as memory:
        memory.set_fact("город", "Омск")
        dialog = MemoryDialog(memory)
        dialog.records.setCurrentRow(0)
        with patch(
            "gui.memory_dialog.QInputDialog.getMultiLineText", return_value=("Казань", True)
        ):
            dialog.edit_selected()
        dialog.close()
    app.processEvents()
    with MemoryManager(db_path=path) as memory:
        assert memory.get_fact("город") == "Казань"


def test_dialog_refusal_keeps_personal_memory(tmp_path: Path) -> None:
    app = QApplication.instance() or QApplication([])
    with MemoryManager(db_path=tmp_path / "memory.db") as memory:
        memory.set_fact("город", "Омск")
        dialog = MemoryDialog(memory)
        with patch(
            "gui.memory_dialog.QMessageBox.question", return_value=QMessageBox.StandardButton.No
        ):
            dialog.reset_memory()
        assert memory.get_fact("город") == "Омск"
        dialog.close()
    app.processEvents()


def test_dialog_reset_preserves_task_checkpoint(tmp_path: Path) -> None:
    app = QApplication.instance() or QApplication([])
    checkpoints = CheckpointStore(tmp_path / "tasks.db")
    run = checkpoints.start("Открыть окно")
    with MemoryManager(db_path=tmp_path / "memory.db") as memory:
        memory.set_fact("город", "Омск")
        memory.add_note("заметка")
        dialog = MemoryDialog(memory)
        with patch(
            "gui.memory_dialog.QMessageBox.question", return_value=QMessageBox.StandardButton.Yes
        ):
            dialog.reset_memory()
        assert not memory.list_facts() and not memory.list_notes(only_active=False)
        dialog.close()
    app.processEvents()
    assert checkpoints.latest_unfinished().run_id == run


def test_history_survives_restart_in_order(tmp_path: Path) -> None:
    path = tmp_path / "memory.db"
    with MemoryManager(db_path=path) as memory:
        memory.log_turn("user", "Привет")
        memory.log_turn("assistant", "Здравствуйте")
    with MemoryManager(db_path=path) as memory:
        assert [x["text"] for x in memory.get_recent_history()] == ["Привет", "Здравствуйте"]


def test_scenario_roundtrip_omits_unsafe_steps(tmp_path: Path) -> None:
    path = tmp_path / "scenarios.db"
    store = ScenarioStore(path)
    scenario = store.save(
        "Документ",
        "Открыть Блокнот",
        [
            {
                "tool": "open_application",
                "success": True,
                "progress": True,
                "params": {"app_name": "Блокнот"},
            },
            {
                "tool": "run_command",
                "success": True,
                "progress": True,
                "params": {"command": "private"},
            },
        ],
    )
    reopened = ScenarioStore(path).get(scenario.id)
    assert reopened is not None and reopened.goal == "Открыть Блокнот"
    assert reopened.hints == ("Открыть приложение: Блокнот",)


def test_scenario_can_be_deleted_across_restarts(tmp_path: Path) -> None:
    path = tmp_path / "scenarios.db"
    saved = ScenarioStore(path).save("Работа", "Открыть окно", [])
    assert ScenarioStore(path).delete(saved.id)
    assert ScenarioStore(path).get(saved.id) is None


def test_invalid_scenario_does_not_create_record(tmp_path: Path) -> None:
    store = ScenarioStore(tmp_path / "scenarios.db")
    with pytest.raises(ValueError):
        store.save("", "Открыть окно", [])
    assert store.list() == []


def test_unknown_action_result_cannot_be_resumed(tmp_path: Path) -> None:
    path = tmp_path / "tasks.db"
    store = CheckpointStore(path)
    run = store.start("Открыть окно")
    store.pending(run)
    registry = MagicMock()
    engine = ReActEngine(MagicMock(), registry, checkpoint_store=CheckpointStore(path))
    result = engine.run_task("Открыть окно", resume_id=run, resume_confirmed=True)
    assert result.status == "blocked"
    registry.execute.assert_not_called()


def test_verified_checkpoint_requires_new_consent(tmp_path: Path) -> None:
    store = CheckpointStore(tmp_path / "tasks.db")
    run = store.start("Открыть окно")
    store.pending(run)
    store.verified(run, {"tool": "open_application", "success": True})
    engine = ReActEngine(MagicMock(), MagicMock(), checkpoint_store=store)
    assert engine.run_task("Открыть окно", resume_id=run).status == "blocked"
    assert store.load(run).state == "ready"
