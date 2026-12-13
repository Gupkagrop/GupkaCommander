"""Проверка устойчивого хранения сценариев."""

from pathlib import Path

import pytest

from core.agent.scenario_store import ScenarioStore


def test_scenario_roundtrip_and_safe_hints(tmp_path: Path) -> None:
    path = tmp_path / "scenarios.db"
    store = ScenarioStore(path)
    steps = [
        {
            "tool": "open_application",
            "success": True,
            "progress": True,
            "params": {"app_name": "Блокнот", "token": "secret"},
        },
        {"tool": "click_screen", "success": True, "progress": True, "params": {"x": 400, "y": 300}},
        {
            "tool": "run_command",
            "success": True,
            "progress": True,
            "params": {"command": "private"},
        },
        {
            "tool": "click_ui_element",
            "success": True,
            "progress": False,
            "params": {"element_name": "Не подтверждено"},
        },
        {
            "tool": "click_ui_element",
            "success": True,
            "progress": True,
            "params": {"element_name": "Сохранить"},
            "output": "private output",
        },
    ]
    saved = store.save("  Работа  ", "  Открой Блокнот  ", steps)
    assert saved.name == "Работа" and saved.goal == "Открой Блокнот"
    assert saved.hints == ("Открыть приложение: Блокнот", "Нажать элемент: Сохранить")
    reopened = ScenarioStore(path)
    assert reopened.list() == [saved] and reopened.get(saved.id) == saved
    assert b"private" not in path.read_bytes() and b"secret" not in path.read_bytes()
    assert reopened.delete(saved.id) and not reopened.delete(saved.id)
    assert reopened.get(saved.id) is None and reopened.list() == []


@pytest.mark.parametrize(("name", "goal"), [("", "цель"), ("имя", ""), ("x" * 121, "цель")])
def test_invalid_scenario_does_not_save(tmp_path: Path, name: str, goal: str) -> None:
    store = ScenarioStore(tmp_path / "scenarios.db")
    with pytest.raises(ValueError):
        store.save(name, goal, [])
    assert store.list() == []
