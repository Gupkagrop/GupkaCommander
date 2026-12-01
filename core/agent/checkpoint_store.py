"""Устойчивое хранение проверенных границ выполнения автономной задачи."""

from __future__ import annotations

import dataclasses
import json
import sqlite3
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any


@dataclasses.dataclass(frozen=True)
class Checkpoint:
    """Состояние задачи без сохранения исполняемой команды незавершённого шага."""

    run_id: str
    goal: str
    state: str
    steps: list[dict[str, Any]]


class CheckpointStore:
    """Атомарные записи SQLite для восстановления после аварийного завершения."""

    def __init__(self, path: Path) -> None:
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS checkpoints "
                "(run_id TEXT PRIMARY KEY, goal TEXT NOT NULL, state TEXT NOT NULL, "
                "steps TEXT NOT NULL)"
            )

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        db = sqlite3.connect(self.path, timeout=5)
        try:
            db.execute("PRAGMA synchronous=FULL")
            with db:
                yield db
        finally:
            db.close()

    def start(self, goal: str) -> str:
        run_id = uuid.uuid4().hex
        with self._connect() as db:
            db.execute("INSERT INTO checkpoints VALUES (?, ?, 'ready', '[]')", (run_id, goal))
        return run_id

    def load(self, run_id: str) -> Checkpoint | None:
        with self._connect() as db:
            row = db.execute(
                "SELECT goal, state, steps FROM checkpoints WHERE run_id = ?", (run_id,)
            ).fetchone()
        if row is None:
            return None
        steps = json.loads(row[2])
        if not isinstance(steps, list) or not all(isinstance(step, dict) for step in steps):
            raise ValueError("Повреждена история контрольной точки")
        return Checkpoint(run_id, row[0], row[1], steps)

    def latest_unfinished(self) -> Checkpoint | None:
        with self._connect() as db:
            row = db.execute(
                "SELECT run_id FROM checkpoints WHERE state != 'completed' "
                "ORDER BY rowid DESC LIMIT 1"
            ).fetchone()
        return self.load(row[0]) if row else None

    def pending(self, run_id: str) -> None:
        self._transition(run_id, "ready", "pending")

    def discard_pending(self, run_id: str) -> None:
        self._transition(run_id, "pending", "ready")

    def verified(self, run_id: str, step: dict[str, Any]) -> None:
        with self._connect() as db:
            row = db.execute(
                "SELECT steps FROM checkpoints WHERE run_id = ? AND state = 'pending'", (run_id,)
            ).fetchone()
            if row is None:
                raise ValueError("Нет ожидающего проверки действия")
            steps = json.loads(row[0])
            steps.append(step)
            db.execute(
                "UPDATE checkpoints SET state = 'ready', steps = ? WHERE run_id = ?",
                (json.dumps(steps, ensure_ascii=False), run_id),
            )

    def complete(self, run_id: str) -> None:
        self._transition(run_id, "ready", "completed")

    def _transition(self, run_id: str, expected: str, state: str) -> None:
        with self._connect() as db:
            result = db.execute(
                "UPDATE checkpoints SET state = ? WHERE run_id = ? AND state = ?",
                (state, run_id, expected),
            )
            if result.rowcount != 1:
                raise ValueError("Недопустимый переход контрольной точки")
