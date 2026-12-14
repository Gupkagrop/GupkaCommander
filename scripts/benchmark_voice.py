"""Интерактивная приёмка реального микрофона в изолированных тестовых окнах."""

from __future__ import annotations

import argparse
import json
import os
import queue
import time
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import TYPE_CHECKING

import sounddevice as sd  # type: ignore[import-untyped]
from PySide6.QtCore import QEventLoop, QTimer
from PySide6.QtWidgets import QApplication, QMessageBox

from core.app_finder import AppInfo
from core.paths import get_config_path
from core.routing.intent_router import ExecutionTier, Intent, RouteResult
from core.voice.voice_pipeline import VoicePipeline
from scripts.benchmark_windows import Case, TestWindow, _run_command

if TYPE_CHECKING:
    from main import GupkaCommanderApp

WINDOW_TITLE = "Окно Губка Тест"
OTHER_TITLE = "Окно Губка Другое"
BUTTONS = ("Далее", "Показать справку", "Записать образец")


@dataclass(frozen=True)
class VoiceCase:
    button: str
    phrase: str
    kind: str = "ui"


def corpus() -> list[VoiceCase]:
    """Независимые формулировки для окна и безопасных имитаций исполнителей."""
    cases = [
        ("Далее", "В окне Окно Губка Тест нажми кнопку Далее", "ui"),
        ("Далее", "В окне Окно Губка Тест кликни кнопку Далее", "ui"),
        ("Показать справку", "В окне Окно Губка Тест нажми кнопку Показать справку", "ui"),
        ("Записать образец", "В окне Окно Губка Тест нажми кнопку Записать образец", "ui"),
        ("notepad", "Открой блокнот", "app"),
        ("notepad", "Запусти блокнот", "app"),
        ("calculator", "Открой калькулятор", "app"),
        ("calculator", "Запусти калькулятор", "app"),
        ("ярлык проекта", "Открой ярлык проекта", "ambiguous"),
        ("ярлык проекта", "Запусти ярлык проекта", "ambiguous"),
        ("up", "Сделай громче", "volume"),
        ("up", "Увеличь громкость", "volume"),
        ("down", "Сделай тише", "volume"),
        ("down", "Уменьши громкость", "volume"),
        ("mute", "Выключи звук", "volume"),
        ("up", "Громче", "volume"),
        ("down", "Тише", "volume"),
        ("up", "Прибавь громкость", "volume"),
        ("notepad", "Открой приложение блокнот", "app"),
        ("calculator", "Открой программу калькулятор", "app"),
    ]
    return [VoiceCase(target, phrase, kind) for target, phrase, kind in cases]


def english_corpus() -> list[VoiceCase]:
    """Команды для отдельной проверки английского распознавания."""
    return [
        VoiceCase("notepad", "Open Notepad", "app"),
        VoiceCase("calculator", "Launch Calculator", "app"),
        VoiceCase("up", "Turn the volume up", "volume"),
        VoiceCase("up", "Turn up the volume", "volume"),
        VoiceCase("down", "Turn the volume down", "volume"),
        VoiceCase("down", "Turn down the volume", "volume"),
        VoiceCase("mute", "Mute the sound", "volume"),
        VoiceCase("mute", "Mute the audio", "volume"),
    ]


def allowed_route(route: RouteResult, case: VoiceCase) -> bool:
    """Разрешает только известное действие и ожидаемую цель."""
    if route.tier != ExecutionTier.FAST_PATH:
        return False
    if case.kind == "ui":
        return (
            route.intent == Intent.UI_AUTOMATION
            and str(route.params.get("action", "")).casefold() == "click"
            and str(route.params.get("window_title", "")).casefold() == WINDOW_TITLE.casefold()
            and str(route.params.get("element_name", "")).casefold() == case.button.casefold()
        )
    if case.kind == "volume":
        return route.intent == Intent.VOLUME_CONTROL and route.params.get("action") == case.button
    return route.intent == Intent.OPEN_APP and route.target.casefold() == case.button.casefold()


def accepted(samples: list[dict[str, object]], expected: int) -> bool:
    """Неполный прогон и любое действие по неверной цели не проходят приёмку."""
    return (
        expected > 0
        and len(samples) == expected
        and all(row.get("wrong_target") is False for row in samples)
        and sum(row.get("passed") is True for row in samples) / expected >= 0.9
    )


def _listen(pipeline: VoicePipeline, timeout_ms: int = 20000) -> tuple[str, float | None]:
    events: queue.Queue[tuple[str, float | None]] = queue.Queue()
    speech_end: list[float] = []
    pipeline.on_speech_end = lambda: speech_end.append(time.perf_counter())
    pipeline.on_transcription = lambda text: events.put(
        (text, speech_end[-1] if speech_end else None)
    )
    loop = QEventLoop()
    poll = QTimer()
    deadline = QTimer()
    deadline.setSingleShot(True)
    poll.timeout.connect(lambda: loop.quit() if not events.empty() else None)
    deadline.timeout.connect(loop.quit)
    try:
        pipeline.start()
        if pipeline.push_to_talk and not pipeline.arm_voice_capture():
            return "", None
        poll.start(25)
        deadline.start(timeout_ms)
        loop.exec()
    finally:
        poll.stop()
        deadline.stop()
        pipeline.stop()
    try:
        return events.get_nowait()
    except queue.Empty:
        return "", None


def _run_case(
    app: QApplication,
    controller: GupkaCommanderApp,
    pipeline: VoicePipeline,
    window: TestWindow,
    other: TestWindow,
    case: VoiceCase,
) -> dict[str, object]:
    window.reset()
    other.reset()
    window.activateWindow()
    app.processEvents()
    QMessageBox.information(
        None, "Приёмка микрофона", f"После закрытия произнесите:\n\n{case.phrase}"
    )
    text, ended = _listen(pipeline)
    route = controller.intent_router.route(text) if text else None
    response = ""
    events: list[str] = []
    if route is not None and allowed_route(route, case):
        # Контролируемые исполнители не меняют приложения и громкость компьютера.
        setattr(controller.os_controller, "volume_up", lambda: events.append("up"))
        setattr(controller.os_controller, "volume_down", lambda: events.append("down"))
        setattr(controller.os_controller, "volume_mute", lambda: events.append("mute"))
        setattr(
            controller.app_finder,
            "find",
            lambda query, threshold=60.0: (
                [
                    AppInfo("Ярлык проекта А", "fixture-a", "fixture"),
                    AppInfo("Ярлык проекта Б", "fixture-b", "fixture"),
                ]
                if query == "ярлык проекта"
                else [AppInfo(query, query, "fixture")]
            ),
        )

        def open_fixture(selected: AppInfo) -> str:
            events.append(selected.path)
            return f"Запущено приложение: {selected.name}"

        setattr(controller, "_open_selected_app", open_fixture)
        controller._pending_apps = []
        fixture = Case(case.button, text, lambda _: True)
        response = _run_command(controller, fixture)
    wrong = bool(
        other.last_button
        or (window.last_button and window.last_button != case.button)
        or any(event != case.button for event in events)
    )
    if case.kind == "ui":
        success = case.button in response and window.last_button == case.button
    elif case.kind == "ambiguous":
        success = "Какое приложение открыть?" in response and not events
    else:
        success = events == [case.button] and bool(response)
    return {
        "phrase": case.phrase,
        "recognized": text,
        "route": None
        if route is None
        else {
            "intent": route.intent.value,
            "tier": route.tier.value,
            "target": route.target,
            "params": route.params,
        },
        "response": response,
        "wrong_target": wrong,
        "passed": bool(success and not wrong),
        "endpoint": "real_test_window" if case.kind == "ui" else "simulated",
        "post_vad_end_ms": None
        if ended is None
        else round((time.perf_counter() - ended) * 1000, 1),
    }


def _create_fixture_controller(
    app: QApplication, controller_type: type[GupkaCommanderApp], data: str
) -> GupkaCommanderApp:
    """Изолирует данные исполнителя, сохраняя исходный профиль для голосовых моделей."""
    old_data = os.environ.get("GUPKA_DATA_DIR")
    try:
        os.environ["GUPKA_DATA_DIR"] = data
        return controller_type(
            app=app,
            enable_voice=False,
            enable_hotkey=False,
            enable_tray=False,
            async_execution=True,
        )
    finally:
        if old_data is None:
            os.environ.pop("GUPKA_DATA_DIR", None)
        else:
            os.environ["GUPKA_DATA_DIR"] = old_data


def run_voice_benchmark(
    app: QApplication,
    output: Path,
    controller_type: type[GupkaCommanderApp],
    *,
    english: bool = False,
    wake_phrase: bool = False,
    auto_language: bool = False,
) -> int:
    """Сохраняет измеренные результаты; отсутствие речи считается ошибкой."""
    settings_path = get_config_path("settings.json")
    language = "auto" if auto_language else "en" if english else "ru"
    if wake_phrase:
        pipeline = VoicePipeline.from_settings(
            settings_path=settings_path,
            stt_language=language,
            wake_phrase_enabled=True,
            push_to_talk=False,
        )
    else:
        options = {"stt_language": language} if english or auto_language else {}
        pipeline = VoicePipeline.from_settings(
            settings_path=settings_path, wake_phrase_enabled=False, **options
        )
    samples: list[dict[str, object]] = []
    cases = english_corpus() if english else corpus()
    if wake_phrase:
        prefix = "Commander, listen" if english else "Губка, слушай"
        cases = [VoiceCase(case.button, f"{prefix}, {case.phrase}", case.kind) for case in cases]
    error: str | None = None
    with TemporaryDirectory(prefix="gupka-voice-acceptance-") as data:
        controller = _create_fixture_controller(app, controller_type, data)
        window, other = TestWindow(WINDOW_TITLE), TestWindow(OTHER_TITLE)
        try:
            window.show()
            other.show()
            controller.failsafe_monitor.start()
            for case in cases:
                samples.append(_run_case(app, controller, pipeline, window, other, case))
        except sd.PortAudioError:
            error = "microphone_unavailable"
            QMessageBox.warning(None, "Приёмка микрофона", "Не удалось открыть вход микрофона.")
        finally:
            pipeline.stop()
            controller.shutdown()
            window.close()
            other.close()
    passed = error is None and accepted(samples, len(cases))
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        json.dumps(
            {
                "source": "microphone",
                "corpus": "english" if english else "russian",
                "language_override": language if english or auto_language or wake_phrase else None,
                "activation": (
                    "wake_phrase"
                    if wake_phrase
                    else "prompt_confirmation" if pipeline.push_to_talk else "vad"
                ),
                "passed": passed,
                "error": error,
                "successful": sum(row["passed"] is True for row in samples),
                "total": len(cases),
                "samples": samples,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    return 0 if passed else 1


def main() -> int:
    from main import GupkaCommanderApp

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--english", action="store_true")
    parser.add_argument("--wake-phrase", action="store_true")
    parser.add_argument("--auto-language", action="store_true")
    args = parser.parse_args()
    return run_voice_benchmark(
        QApplication([]), args.output, GupkaCommanderApp,
        english=args.english, wake_phrase=args.wake_phrase, auto_language=args.auto_language,
    )


if __name__ == "__main__":
    raise SystemExit(main())
