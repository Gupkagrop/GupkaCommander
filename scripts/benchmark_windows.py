"""Проверяет команды на настоящем рабочем столе Windows и сохраняет результаты в JSON."""

from __future__ import annotations

import argparse
import json
import os
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import TYPE_CHECKING

from PySide6.QtCore import QEventLoop, QTimer
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from core.app_finder import AppInfo
from core.task_trace import TaskTrace

if TYPE_CHECKING:
    from main import GupkaCommanderApp

_WINDOW_TITLE = "Gupka Windows Benchmark"


@dataclass(frozen=True)
class Case:
    name: str
    command: str
    verify: Callable[[str], bool]
    before: Callable[[], None] | None = None
    cancelled: bool = False


class TestWindow(QWidget):
    """Контролируемое окно с реальными элементами UI Automation."""

    def __init__(self, title: str = _WINDOW_TITLE) -> None:
        super().__init__()
        self.setWindowTitle(title)
        self.layout_box = QVBoxLayout(self)
        self.field = QLineEdit()
        self.field.setAccessibleName("Название записи")
        self.layout_box.addWidget(self.field)
        self.flag = QCheckBox("Запомнить выбор")
        self.layout_box.addWidget(self.flag)
        self.last_button = ""
        for name in ("Записать образец", "Далее", "Очистить журнал", "Показать справку"):
            button = QPushButton(name)
            button.clicked.connect(lambda _checked=False, value=name: self._remember(value))
            self.layout_box.addWidget(button)
        self.resize(400, 260)

    def _remember(self, label: str) -> None:
        self.last_button = label

    def reset(self) -> None:
        self.field.show()
        self.field.clear()
        self.flag.setChecked(False)
        self.last_button = ""


def _case_text(window: TestWindow, name: str, text: str, initial: str = "") -> Case:
    return Case(
        name,
        f"в окне {window.windowTitle()}, введи в поле Название записи текст «{text}»",
        lambda answer: "Введен текст" in answer and window.field.text() == initial + text,
        lambda: window.field.setText(initial),
    )


def _case_button(window: TestWindow, prefix: str, name: str) -> Case:
    return Case(
        name,
        f"{prefix}нажми кнопку {name}",
        lambda reply: name in reply and window.last_button == name,
    )


def _cases(window: TestWindow, other: TestWindow, controller: GupkaCommanderApp) -> list[Case]:
    prefix = f"в окне {_WINDOW_TITLE}, "
    same_name = _case_text(window, "поля в разных окнах", "Целевое")

    def prepare_other_window() -> None:
        other.field.setText("Исходное")
        other.activateWindow()

    return [
        _case_text(window, "ввод в пустое поле", "Тест"),
        _case_text(window, "дописать к значению", "конец", "начало "),
        _case_text(window, "пробелы", "три слова подряд"),
        _case_text(window, "латиница", "Windows test"),
        _case_text(window, "путь как текст", r"C:\Bench\Sample"),
        _case_text(window, "символы кириллицы", "Ёжик — образец"),
        Case(
            same_name.name,
            same_name.command,
            lambda reply: same_name.verify(reply) and other.field.text() == "Исходное",
            prepare_other_window,
        ),
        *[
            _case_button(window, prefix, button)
            for button in ("Записать образец", "Далее", "Очистить журнал", "Показать справку")
        ],
        Case(
            "выставить флажок",
            f"{prefix}поставь галочку Запомнить выбор",
            lambda reply: window.flag.isChecked() and "включен" in reply,
        ),
        Case(
            "снять флажок",
            f"{prefix}сними галочку Запомнить выбор",
            lambda reply: not window.flag.isChecked() and "отключен" in reply,
            lambda: window.flag.setChecked(True),
        ),
        Case(
            "несуществующее поле",
            f"{prefix}введи в поле ZZZZZZZ текст Ошибка",
            lambda reply: "недоступно" in reply and not window.field.text(),
        ),
        Case(
            "элемент исчез",
            f"{prefix}введи в поле Исчезнувшее текст Ошибка",
            lambda reply: "недоступно" in reply and not window.field.text(),
            window.field.hide,
        ),
        Case(
            "отмена перед вводом",
            same_name.command,
            lambda reply: "прервана" in reply and not window.field.text(),
            cancelled=True,
        ),
        Case(
            "отмена перед кликом",
            f"{prefix}нажми кнопку Далее",
            lambda reply: "прервана" in reply and not window.last_button,
            cancelled=True,
        ),
        Case("запуск Блокнота", "открой блокнот", lambda reply: "Запущено приложение" in reply),
        Case(
            "неоднозначное название",
            "открой Ярлык проекта",
            lambda reply: "Какое приложение открыть?" in reply,
        ),
        Case(
            "статус драйвера NVIDIA",
            "Проверь, есть ли обновление драйвера NVIDIA",
            lambda reply: (
                controller.react_engine is not None
                and controller.react_engine.last_result is not None
                and controller.react_engine.last_result.status == "succeeded"
                and controller.react_engine.last_result.evidence is not None
                and controller.react_engine.last_result.evidence.kind == "driver"
                and bool(reply)
            ),
        ),
    ]


def _run_command(controller: GupkaCommanderApp, case: Case) -> str:
    if case.cancelled:
        controller._on_agent_abort_requested()
        return controller.execute_command(case.command, TaskTrace())
    if not controller.execute_command_async(case.command):
        raise RuntimeError("Команда не принята")
    worker = controller._command_worker
    assert worker is not None
    loop = QEventLoop()
    timer = QTimer()
    timer.setSingleShot(True)
    timer.timeout.connect(loop.quit)
    reply: list[str] = []
    worker.command_completed.connect(reply.append)
    worker.finished.connect(loop.quit)
    consent_timer = QTimer()
    if case.name == "Очистить журнал":
        def consent_for_fixture() -> None:
            dialog = QApplication.activeModalWidget()
            if (
                isinstance(dialog, QMessageBox)
                and f"Цель: {_WINDOW_TITLE}\n" in dialog.text()
                and "Нажать «Очистить журнал»" in dialog.text()
            ):
                button = dialog.button(QMessageBox.StandardButton.Yes)
                if button is not None:
                    button.click()

        consent_timer.timeout.connect(consent_for_fixture)
        consent_timer.start(25)
    timer.start(25_000)
    loop.exec()
    timer.stop()
    consent_timer.stop()
    if not reply:
        raise RuntimeError("Не получен результат команды")
    return reply[0]


def _run(app: QApplication, controller: GupkaCommanderApp) -> list[dict[str, object]]:
    window = TestWindow()
    other = TestWindow("Gupka Windows Benchmark Other")
    find = controller.app_finder.find

    def find_with_fixture(query: str, threshold: float = 60.0) -> list[AppInfo]:
        if "ярлык проекта" in query.casefold():
            return [
                AppInfo("Ярлык проекта А", "notepad.exe", "verification"),
                AppInfo("Ярлык проекта Б", "notepad.exe", "verification"),
            ]
        return find(query, threshold)

    controller.app_finder.find = find_with_fixture  # type: ignore[method-assign]
    samples: list[dict[str, object]] = []
    controller.failsafe_monitor.start()
    try:
        window.show()
        other.show()
        cases = _cases(window, other, controller)
        for run in range(1, 4):
            for case in cases:
                window.reset()
                other.reset()
                if case.before is not None:
                    case.before()
                app.processEvents()
                start = time.perf_counter()
                answer = _run_command(controller, case)
                samples.append(
                    {
                        "case": case.name,
                        "run": run,
                        "passed": case.verify(answer),
                        "ms": round((time.perf_counter() - start) * 1000, 1),
                        "response": answer,
                    }
                )
    finally:
        controller.shutdown()
        other.close()
        window.close()
    return samples


def run_windows_benchmark(
    app: QApplication,
    output: Path,
    controller_type: type[GupkaCommanderApp],
) -> int:
    """Выполняет три независимых прогона и проверяет долю правильных исходов."""
    with TemporaryDirectory(prefix="gupka-acceptance-") as data:
        os.environ["GUPKA_DATA_DIR"] = data
        controller = controller_type(
            app=app,
            enable_voice=False,
            enable_hotkey=False,
            enable_tray=False,
            async_execution=True,
        )
        samples = _run(app, controller)
    passed = sum(row["passed"] is True for row in samples)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        json.dumps(
            {"passed": passed, "total": len(samples), "samples": samples},
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    return 0 if passed >= 54 else 1


def main() -> int:
    from main import GupkaCommanderApp

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    return run_windows_benchmark(QApplication([]), args.output, GupkaCommanderApp)


if __name__ == "__main__":
    raise SystemExit(main())
