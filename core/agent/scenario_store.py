"""Хранение именованных сценариев."""

import json
import sqlite3
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class Scenario:
    """Цель и подсказки для нового выполнения."""

    id: str
    name: str
    goal: str
    hints: tuple[str, ...]


_ACTIONS = {
    "open_application": ("Открыть приложение", "app_name"),
    "click_ui_element": ("Нажать элемент", "element_name"),
    "type_into_ui_element": ("Ввести текст в поле", "element_name"),
    "inspect_ui_elements": ("Прочитать элементы", "window_title"),
}


def _hints(steps: list[dict[str, Any]]) -> tuple[str, ...]:
    hints = []
    for step in steps:
        if step.get("success") is not True or step.get("progress") is not True:
            continue
        tool = step.get("tool")
        if not isinstance(tool, str) or tool not in _ACTIONS:
            continue
        label, field = _ACTIONS[tool]
        params = step.get("params")
        value = params.get(field) if isinstance(params, dict) else None
        if not isinstance(value, str) or not value.strip() or len(value) > 160:
            continue
        if any(ord(char) < 32 for char in value):
            continue
        hints.append(f"{label}: {value.strip()}")
    return tuple(hints)


class ScenarioStore:
    """Отдельная SQLite-база пользовательских сценариев."""

    def __init__(self, path: Path) -> None:
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS scenarios "
                "(id TEXT PRIMARY KEY, name TEXT NOT NULL, goal TEXT NOT NULL, hints TEXT NOT NULL)"
            )

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        db = sqlite3.connect(self.path, timeout=5)
        try:
            with db:
                yield db
        finally:
            db.close()

    def save(self, name: str, goal: str, steps: list[dict[str, Any]]) -> Scenario:
        """Сохраняет цель и проверенные подсказки шагов."""
        clean_name, clean_goal = name.strip(), goal.strip()
        if not clean_name or len(clean_name) > 120 or not clean_goal or len(clean_goal) > 10000:
            raise ValueError("Укажите название и цель сценария допустимой длины.")
        scenario = Scenario(uuid.uuid4().hex, clean_name, clean_goal, _hints(steps))
        with self._connect() as db:
            db.execute(
                "INSERT INTO scenarios VALUES (?, ?, ?, ?)",
                (
                    scenario.id,
                    scenario.name,
                    scenario.goal,
                    json.dumps(scenario.hints, ensure_ascii=False),
                ),
            )
        return scenario

    @staticmethod
    def _from_row(row: tuple[str, str, str, str]) -> Scenario:
        hints = json.loads(row[3])
        if not isinstance(hints, list) or not all(isinstance(item, str) for item in hints):
            raise ValueError("Повреждены данные сценария.")
        return Scenario(row[0], row[1], row[2], tuple(hints))

    def list(self) -> list[Scenario]:
        """Возвращает сценарии в порядке сохранения."""
        with self._connect() as db:
            rows = db.execute(
                "SELECT id, name, goal, hints FROM scenarios ORDER BY rowid"
            ).fetchall()
        return [self._from_row(row) for row in rows]

    def get(self, scenario_id: str) -> Scenario | None:
        """Возвращает сценарий по идентификатору."""
        with self._connect() as db:
            row = db.execute(
                "SELECT id, name, goal, hints FROM scenarios WHERE id = ?", (scenario_id,)
            ).fetchone()
        return self._from_row(row) if row is not None else None

    def delete(self, scenario_id: str) -> bool:
        """Удаляет сценарий по идентификатору."""
        with self._connect() as db:
            return db.execute("DELETE FROM scenarios WHERE id = ?", (scenario_id,)).rowcount == 1
