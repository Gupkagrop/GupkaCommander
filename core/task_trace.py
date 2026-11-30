"""Локальные измерения одной команды без текста и содержимого рабочего стола."""

import logging
import time
import uuid
from dataclasses import dataclass, field


@dataclass(frozen=True)
class TaskTrace:
    task_id: str = field(default_factory=lambda: uuid.uuid4().hex)
    started: float = field(default_factory=time.perf_counter)

    def mark(self, stage: str, duration_ms: float | None = None) -> None:
        elapsed = 1000 * (time.perf_counter() - self.started)
        logging.getLogger("gupka.timing").info(
            "task=%s stage=%s elapsed_ms=%.1f duration_ms=%.1f",
            self.task_id,
            stage,
            elapsed,
            elapsed if duration_ms is None else duration_ms,
        )
