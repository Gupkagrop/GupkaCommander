"""Измеряет задержку ответов 30 синтетических запросов через GUI."""

from __future__ import annotations

import json
import logging
import math
import os
import re
import time
from dataclasses import asdict
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import TYPE_CHECKING

from PySide6.QtWidgets import QApplication

from core.brain.llama_manager import LlamaServerManager
from core.brain.model_lifecycle import ModelState
from core.paths import get_bin_dir, get_models_dir

if TYPE_CHECKING:
    from main import GupkaCommanderApp

PROMPTS = (
    "Что такое радуга?",
    "Почему небо голубое?",
    "Как образуются облака?",
    "Объясни что такое атом.",
    "Почему листья зеленые?",
    "Чем планета отличается от звезды?",
    "Что означает слово метафора?",
    "Как устроена библиотека?",
    "Чем роман отличается от рассказа?",
    "Что такое музыкальный ритм?",
    "Назови свойства воды.",
    "Как растения получают энергию?",
    "Почему наступает ночь?",
    "Что такое сила тяжести?",
    "Чем море отличается от океана?",
    "Что такое алгоритм?",
    "Что хранится в оперативной памяти?",
    "Для чего нужны резервные копии?",
    "Что такое шифрование?",
    "Что такое компьютерная сеть?",
    "Как работает компас?",
    "Почему меняются времена года?",
    "Что такое экосистема?",
    "Зачем людям сон?",
    "Чем квадрат отличается от прямоугольника?",
    "Что означает среднее арифметическое?",
    "Как измеряют температуру?",
    "Что такое переработка отходов?",
    "Как хранить книги?",
    "Что такое фотосинтез?",
)
_PATTERN = re.compile(r"task=(\S+) stage=(\S+) elapsed_ms=([\d.]+)")


class TimingCollector(logging.Handler):
    """Сохраняет только анонимные идентификаторы и отметки времени."""

    def __init__(self) -> None:
        super().__init__(logging.INFO)
        self.stages: dict[str, dict[str, float]] = {}
        self.counts: dict[str, dict[str, int]] = {}

    def emit(self, record: logging.LogRecord) -> None:
        match = _PATTERN.search(record.getMessage())
        if match:
            task_id, stage, elapsed = match.groups()
            self.stages.setdefault(task_id, {}).setdefault(stage, float(elapsed))
            counts = self.counts.setdefault(task_id, {})
            counts[stage] = counts.get(stage, 0) + 1


def _wait(app: QApplication, predicate: object, timeout: float) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        app.processEvents()
        if callable(predicate) and predicate():
            return True
        time.sleep(0.01)
    return False


def _sample(
    app: QApplication, controller: GupkaCommanderApp, collector: TimingCollector, prompt: str
) -> dict[str, object]:
    previous_ids = set(collector.stages)
    controller.spotlight_bar.command_submitted.emit(prompt)
    new_ids = set(collector.stages) - previous_ids
    if len(new_ids) != 1:
        return {"task_id": None, "completed": False, "error": "not accepted"}
    task_id = new_ids.pop()
    worker = controller._command_worker
    assert worker is not None
    completed = _wait(app, lambda: not worker.isRunning(), 120)
    if not completed:
        controller._on_agent_abort_requested()
        _wait(app, lambda: not worker.isRunning(), 10)
    _wait(app, lambda: "first_visible_response" in collector.stages.get(task_id, {}), 2)
    return {
        "task_id": task_id,
        "completed": completed,
        "completed_events": collector.counts.get(task_id, {}).get("completed", 0),
        "stages_ms": collector.stages.get(task_id, {}),
    }


def run_chat_benchmark(
    app: QApplication, output: Path, controller_type: type[GupkaCommanderApp]
) -> int:
    """Запускает реальную модель и сохраняет результаты без текстов запросов и ответов."""
    models = (
        Path(os.environ["GUPKA_BENCHMARK_MODELS"])
        if "GUPKA_BENCHMARK_MODELS" in os.environ
        else get_models_dir()
    )
    binaries = (
        Path(os.environ["GUPKA_BENCHMARK_BIN"])
        if "GUPKA_BENCHMARK_BIN" in os.environ
        else get_bin_dir()
    )
    previous_data = os.environ.get("GUPKA_DATA_DIR")
    collector = TimingCollector()
    timing_logger = logging.getLogger("gupka.timing")
    previous_level = timing_logger.level
    timing_logger.setLevel(logging.INFO)
    timing_logger.addHandler(collector)
    try:
        with TemporaryDirectory(prefix="gupka-chat-bench-") as data:
            os.environ["GUPKA_DATA_DIR"] = data
            controller = controller_type(
                app=app,
                enable_voice=False,
                enable_hotkey=False,
                enable_tray=False,
                enable_llm_autostart=True,
                async_execution=True,
            )
            manager = LlamaServerManager(
                models_dir=models,
                bin_dir=binaries,
                settings_path=controller.llama_manager.settings_path,
            )
            controller.llama_manager = manager
            if controller.model_lifecycle is not None:
                controller.model_lifecycle._manager = manager
            samples: list[dict[str, object]] = []
            cold_samples: list[dict[str, object]] = []
            try:
                controller.start()
                lifecycle = controller.model_lifecycle
                if lifecycle is None:
                    raise RuntimeError("Отсутствует управление моделью")
                _wait(
                    app, lambda: lifecycle.status.state in {ModelState.READY, ModelState.ERROR}, 180
                )
                status = lifecycle.status
                profile = asdict(status)
                profile["binary"] = str(status.binary) if status.binary else None
                if status.state == ModelState.READY:
                    for prompt in PROMPTS:
                        samples.append(_sample(app, controller, collector, prompt))
                        if not samples[-1]["completed"]:
                            break
                    for prompt in PROMPTS[:5]:
                        if not lifecycle.release_idle():
                            break
                        if not _wait(
                            app, lambda: lifecycle.status.state == ModelState.UNLOADED, 30
                        ):
                            break
                        cold_samples.append(_sample(app, controller, collector, prompt))
                        if not cold_samples[-1]["completed"]:
                            break
            finally:
                controller.shutdown()
    finally:
        timing_logger.removeHandler(collector)
        timing_logger.setLevel(previous_level)
        if previous_data is None:
            os.environ.pop("GUPKA_DATA_DIR", None)
        else:
            os.environ["GUPKA_DATA_DIR"] = previous_data
    visible = sorted(
        float(stages["first_visible_response"])
        for row in samples
        if isinstance((stages := row.get("stages_ms")), dict) and "first_visible_response" in stages
    )
    completed_count = sum(row["completed"] is True for row in samples)
    result = {
        "profile": profile,
        "requested": len(PROMPTS),
        "completed": completed_count,
        "visible_count": len(visible),
        "first_visible_p95_ms": visible[math.ceil(len(visible) * 0.95) - 1] if visible else None,
        "samples": samples,
        "cold_samples": cold_samples,
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        json.dumps(result, ensure_ascii=False, indent=2, default=str), encoding="utf-8"
    )
    all_samples = samples + cold_samples
    valid_events = all(row.get("completed_events") == 1 for row in all_samples)
    model_responses = all(
        isinstance(stages := row.get("stages_ms"), dict)
        and "model_ready" in stages
        and "first_text" in stages
        for row in all_samples
    )
    passed = (
        completed_count == len(PROMPTS)
        and len(visible) == len(PROMPTS)
        and visible[math.ceil(len(visible) * 0.95) - 1] <= 1500
        and len(cold_samples) == 5
        and all(row.get("completed") is True for row in cold_samples)
        and valid_events
        and model_responses
    )
    return 0 if passed else 1
