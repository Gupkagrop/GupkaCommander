"""
> [!NOTE]
> Модуль main: Главная точка входа приложения GupkaCommander.
> Инициализирует QApplication, компоненты быстрого пути (AppFinder, OSController),
> маршрутизатор намерений (IntentRouter), когнитивное ядро (LocalLLMClient),
> визуальный агент (VisionAgent), голосовой конвейер (VoicePipeline),
> плавающее окно ввода (SpotlightBar), системный трей (TrayManager)
> и глобальный диспетчер горячих клавиш (HotkeyManager).
"""

from __future__ import annotations

import argparse
import ctypes
import inspect
import json
import logging
import os
import queue
import sqlite3
import subprocess
import sys
import threading
from collections.abc import Callable, Iterator
from contextlib import nullcontext
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any

import win32gui  # type: ignore[import-untyped]
from PySide6.QtCore import QObject, Qt, QThread, QTimer, Signal
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication, QMessageBox
from uiautomation import UIAutomationInitializerInThread

from core.agent.checkpoint_store import CheckpointStore
from core.agent.react_loop import AgentStepEvent, ReActEngine
from core.agent.scenario_store import Scenario, ScenarioStore
from core.agent.step_verifier import StepVerifier
from core.agent.task_pause import TaskPause
from core.agent.tool_registry import ToolRegistry
from core.app_finder import AppFinder, AppInfo
from core.brain.attachments import (
    Attachment,
    AttachmentError,
    load_attachment,
    openrouter_supports_attachment,
)
from core.brain.llama_manager import LlamaServerManager
from core.brain.llm_client import (
    DEFAULT_CHAT_SYSTEM_PROMPT,
    LocalLLMClient,
    PlannerUnavailableError,
)
from core.brain.model_lifecycle import ModelLifecycle, ModelState
from core.brain.model_settings import parse_local_model_settings
from core.browser.cdp_bridge import BrowserCDPBridge
from core.consent import (
    ConsentRequiredError,
    ConsentTarget,
    has_bound_shell_effect,
    request_consent,
    unbound_effect,
)
from core.failsafe import FailSafeMonitor, get_failsafe_monitor
from core.memory import MemoryManager
from core.os_controller import DangerousCommandError, OSController, ShellExecutor, WindowIdentity
from core.paths import (
    get_config_path,
    get_data_root,
    get_database_path,
    get_icon_path,
    get_logs_dir,
)
from core.routing.intent_router import ExecutionTier, Intent, IntentRouter, RouteResult
from core.routing.jev import suggest_application
from core.task_trace import TaskTrace
from core.uia import UIAutomationManager
from core.uia.uia_controller import verify_text_entry
from core.vision.screen_capture import ScreenCapture
from core.vision.som_annotator import SoMAnnotator
from core.vision.vision_agent import ActionFailedError, VisionAgent
from core.voice.sentence_streamer import SentenceAccumulator
from core.voice.voice_pipeline import PipelineState, VoicePipeline
from gui.consent_dialog import ConsentDialogBridge
from gui.hotkey_manager import MOD_CONTROL, MOD_SHIFT, HotkeyManager
from gui.spotlight_bar import SpotlightBar
from gui.tray_icon import TrayManager
from gui.visible_latency import FirstVisibleResponse

logger = logging.getLogger("gupka.main")


def setup_logging(log_level: int = logging.INFO) -> Path:
    """Настраивает ротируемое файловое логирование и консольный вывод (при наличии stderr)."""
    log_file = get_logs_dir() / "gupka.log"
    root_logger = logging.getLogger()
    root_logger.setLevel(log_level)

    formatter = logging.Formatter("%(asctime)s [%(levelname)s] (%(name)s) %(message)s")

    has_file_handler = any(
        isinstance(h, RotatingFileHandler) and Path(getattr(h, "baseFilename", "")) == log_file
        for h in root_logger.handlers
    )
    if not has_file_handler:
        file_handler = RotatingFileHandler(
            log_file,
            maxBytes=2 * 1024 * 1024,
            backupCount=3,
            encoding="utf-8",
        )
        file_handler.setFormatter(formatter)
        root_logger.addHandler(file_handler)

    if sys.stderr is not None:
        has_stream_handler = any(
            isinstance(h, logging.StreamHandler) and not isinstance(h, RotatingFileHandler)
            for h in root_logger.handlers
        )
        if not has_stream_handler:
            stream_handler = logging.StreamHandler(sys.stderr)
            stream_handler.setFormatter(formatter)
            root_logger.addHandler(stream_handler)

    return log_file


class VoiceBridge(QObject):
    """
    Потокобезопасный мост между фоновыми потоками (VoicePipeline, CommandWorker) и GUI Qt.

    Принимает вызовы из фонового потока и пересылает их через сигналы Qt,
    гарантируя безопасное обновление виджетов без кросс-потоковых ошибок и фризов UI.
    """

    transcription_received = Signal(str)
    tagged_transcription_received = Signal(str, int)
    state_changed = Signal(str)
    audio_level_received = Signal(float)
    chat_message_requested = Signal(str, str, str)
    traced_response_requested = Signal(str, str, bool, object)
    traced_stream_started = Signal(object)
    input_clear_requested = Signal()
    stream_card_started = Signal()
    stream_chunk_received = Signal(str)
    stream_card_finished = Signal(str)
    quick_result = Signal(str)
    compact_history = Signal(str, str, str)
    agent_step_received = Signal(object)
    agent_progress_changed = Signal(bool, int, int, str, str)
    agent_pause_available = Signal(bool)
    context_chips_refresh_requested = Signal()


class CommandWorker(QThread):
    """Фоновый поток Qt для неблокирующего выполнения команд и SSE-стриминга."""

    command_completed = Signal(str)

    def __init__(
        self,
        runner: Callable[[str], str],
        command_text: str,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._runner = runner
        self._command_text = command_text

    def run(self) -> None:
        """Выполняет команду в фоновом потоке и отправляет итоговый ответ сигналом."""
        with UIAutomationInitializerInThread():
            result = self._runner(self._command_text)
        self.command_completed.emit(result)


class GupkaCommanderApp(QObject):
    """
    Главный контроллер приложения GupkaCommander.

    Координирует:
    - Ввод пользователя через SpotlightBar или голос (VoicePipeline).
    - Маршрутизацию и выполнение команд через OSController и AppFinder.
    - Озвучивание результатов (TTS).
    - Синхронизацию статусов с WaveformWidget и TrayManager.
    - Переключение видимости по Alt+Space (HotkeyManager).
    """

    def __init__(
        self,
        app: QApplication | None = None,
        app_finder: AppFinder | None = None,
        os_controller: OSController | None = None,
        voice_pipeline: VoicePipeline | None = None,
        spotlight_bar: SpotlightBar | None = None,
        tray_manager: TrayManager | None = None,
        hotkey_manager: HotkeyManager | None = None,
        intent_router: IntentRouter | None = None,
        llm_client: LocalLLMClient | None = None,
        vision_agent: VisionAgent | None = None,
        uia_manager: UIAutomationManager | None = None,
        failsafe_monitor: FailSafeMonitor | None = None,
        memory_manager: MemoryManager | None = None,
        llama_manager: LlamaServerManager | None = None,
        browser_bridge: BrowserCDPBridge | None = None,
        som_annotator: SoMAnnotator | None = None,
        tool_registry: ToolRegistry | None = None,
        step_verifier: StepVerifier | None = None,
        react_engine: ReActEngine | None = None,
        checkpoint_store: CheckpointStore | None = None,
        enable_voice: bool = True,
        enable_hotkey: bool = True,
        enable_tray: bool = True,
        enable_llm_autostart: bool = False,
        async_execution: bool = False,
    ) -> None:
        """
        Инициализация главного контроллера с поддержкой внедрения зависимостей.

        Args:
            app: Экземпляр QApplication.
            app_finder: Модуль поиска установленных программ Windows.
            os_controller: Фасад системного управления OSController.
            voice_pipeline: Голосовой конвейер VoicePipeline.
            spotlight_bar: Главная поисковая строка SpotlightBar.
            tray_manager: Иконка в системном трее TrayManager.
            hotkey_manager: Глобальный перехватчик горячих клавиш.
            intent_router: Маршрутизатор намерений IntentRouter.
            llm_client: Клиент взаимодействия с локальной LLM/VLM.
            vision_agent: Агент визуального взаимодействия с экраном.
            uia_manager: Менеджер Microsoft UI Automation.
            failsafe_monitor: Монитор безопасности FailSafe для прерывания операций по Esc.
            memory_manager: Менеджер долговременной памяти SQLite.
            llama_manager: Менеджер локальных серверов llama-server (:8080 VLM, :8081 TTS).
            browser_bridge: Лёгкий мост Chrome/Edge DevTools Protocol.
            som_annotator: Set-of-Mark аннотатор скриншотов.
            tool_registry: Реестр инструментов автономного агента.
            step_verifier: Верификатор шагов ReAct (anti-loop, FailSafe).
            react_engine: Автономный ReAct-движок компьютерного управления.
            enable_voice: Флаг активации голосового конвейера.
            enable_hotkey: Флаг активации глобального хоткея Alt+Space.
            enable_tray: Флаг отображения системного трея.
        """
        super().__init__()

        # 1. Qt Application
        existing_app = app or QApplication.instance()
        if not isinstance(existing_app, QApplication):
            self._app = QApplication(sys.argv)
        else:
            self._app = existing_app

        # 2. Компоненты ядра (Core)
        self.app_finder = app_finder or AppFinder()
        self.os_controller = os_controller or OSController()
        self.intent_router = intent_router or IntentRouter()
        self._cloud_vision_client: LocalLLMClient | None = None
        if llm_client is None:
            self.llm_client, self._model_source, self._cloud_vision_client = (
                self._configured_llm_client(self.intent_router)
            )
        else:
            self.llm_client, self._model_source = llm_client, "bundled"
        self._file_cloud, self._cloud_text_client = self._hybrid_clients()
        self.vision_agent = vision_agent or VisionAgent()
        self.uia_manager = uia_manager or UIAutomationManager()
        self.failsafe_monitor = failsafe_monitor or get_failsafe_monitor()
        self.memory_manager = memory_manager or MemoryManager(
            db_path=get_database_path("memory.db")
        )
        self.llama_manager = llama_manager or LlamaServerManager()
        self.model_lifecycle = (
            ModelLifecycle(self.llama_manager)
            if enable_llm_autostart
            and llama_manager is None
            and llm_client is None
            and self._model_source in {"bundled", "hybrid_bundled"}
            and self.llm_client.api_base == "http://127.0.0.1:8080/v1"
            else None
        )
        self._task_trace: TaskTrace | None = None
        self._agent_pause: TaskPause | None = None
        self._pending_apps: list[AppInfo] = []
        self._compact_task = False
        self._task_goal = ""
        self.browser_bridge = browser_bridge or BrowserCDPBridge()
        self.som_annotator = som_annotator or SoMAnnotator()
        self.tool_registry: ToolRegistry | None = tool_registry
        self.step_verifier: StepVerifier | None = step_verifier
        self.react_engine: ReActEngine | None = react_engine
        self._checkpoint_store = checkpoint_store
        self._startup_resume_id: str | None = None
        self.enable_llm_autostart = enable_llm_autostart
        self._async_execution: bool = async_execution
        self._command_worker: CommandWorker | None = None
        self._active_stream_card: Any | None = None
        self._stream_ui_tokens: list[str] = []
        self._agent_step_cards: dict[int, Any] = {}
        self._current_response_streamed: bool = False
        self._audio_streamed: bool = False
        self._is_shutting_down: bool = False
        self._is_executing_command: bool = False
        self._memory_dialog_open = False
        self._scenario_dialog_open = False
        self._scenario_candidate: tuple[str, list[dict[str, Any]]] | None = None
        self._last_agent_goal: str = ""
        self._applying_ui_settings: bool = False
        self._voice_was_running_before_delete: bool = False
        self._execution_lock: threading.Lock = threading.Lock()
        self.voice_bridge = VoiceBridge()
        self._abort_timer = QTimer(self)
        self._abort_timer.setInterval(40)
        self._abort_timer.timeout.connect(self._stop_aborted_audio)
        self._abort_audio_handled = False

        # 3. Голосовой конвейер (с подавлением акустического эха при воспроизведении TTS)
        self.enable_voice = enable_voice
        self.voice_pipeline = voice_pipeline or VoicePipeline.from_settings(
            on_tagged_transcription=self.voice_bridge.tagged_transcription_received.emit,
            on_wake_detected=lambda: self.voice_bridge.quick_result.emit("Слушаю одну команду"),
            on_state_changed=self._on_voice_state_changed,
            on_audio_level=self._on_audio_level,
            echo_guard=True,
        )

        # 4. Пользовательский интерфейс (GUI)
        self.spotlight_bar = spotlight_bar or SpotlightBar()
        self._consent_dialog = ConsentDialogBridge(self.failsafe_monitor.is_aborted)
        self.tray_manager = tray_manager or TrayManager()
        self.hotkey_manager = hotkey_manager or HotkeyManager()
        self._voice_hotkey = HotkeyManager(
            modifiers=MOD_CONTROL | MOD_SHIFT, pynput_shortcut="<ctrl>+<shift>+<space>"
        )
        self._voice_hotkey.hotkey_pressed.connect(self._arm_voice_capture)

        self.enable_hotkey = enable_hotkey
        self.enable_tray = enable_tray

        self._connect_signals()
        self._apply_ui_settings()
        self._ensure_react_engine()

    def _ensure_react_engine(self) -> ReActEngine | None:
        """Лениво собирает ToolRegistry, StepVerifier и ReActEngine из зависимостей приложения."""
        if self.react_engine is not None:
            return self.react_engine
        try:
            raw_screen_capture = getattr(self.vision_agent, "screen_capture", None)
            screen_capture: ScreenCapture | None
            if isinstance(raw_screen_capture, ScreenCapture):
                screen_capture = raw_screen_capture
            elif isinstance(self.vision_agent, VisionAgent):
                screen_capture = ScreenCapture()
            else:
                screen_capture = raw_screen_capture

            if self.tool_registry is None:
                self.tool_registry = ToolRegistry(
                    os_controller=self.os_controller,
                    app_finder=self.app_finder,
                    uia_manager=self.uia_manager,
                    browser_bridge=self.browser_bridge,
                    vision_agent=self.vision_agent,
                    som_annotator=self.som_annotator,
                    memory_manager=self.memory_manager,
                    failsafe_monitor=self.failsafe_monitor,
                    consent_confirm=self._consent_dialog.confirm,
                )
            if self.step_verifier is None:
                self.step_verifier = StepVerifier(
                    screen_capture=screen_capture,
                    uia_manager=self.uia_manager,
                    browser_bridge=self.browser_bridge,
                    som_annotator=self.som_annotator,
                    failsafe_monitor=self.failsafe_monitor,
                )
            self.react_engine = ReActEngine(
                llm_client=self.llm_client,
                tool_registry=self.tool_registry,
                step_verifier=self.step_verifier,
                memory_manager=self.memory_manager,
                browser_bridge=self.browser_bridge,
                uia_manager=self.uia_manager,
                screen_capture=screen_capture,
                som_annotator=self.som_annotator,
                failsafe_monitor=self.failsafe_monitor,
                checkpoint_store=self._checkpoint_store,
                include_memory_context=self._model_source != "openrouter",
                cloud_vision_client=self._cloud_vision_client,
                cloud_text_client=self._cloud_text_client,
            )
        except Exception as exc:
            logger.warning("Не удалось инициализировать ReActEngine: %s", exc)
            self.react_engine = None
        return self.react_engine

    @staticmethod
    def _configured_llm_client(
        router: IntentRouter,
    ) -> tuple[LocalLLMClient, str, LocalLLMClient | None]:
        """Создаёт клиент, выбранный в профиле при запуске приложения."""
        try:
            path = get_config_path("settings.json")
            settings = parse_local_model_settings(json.loads(path.read_text(encoding="utf-8")))
        except (OSError, ValueError) as exc:
            logger.warning("Не удалось прочитать настройки текстовой модели: %s", exc)
            return LocalLLMClient(router=router), "bundled", None
        if settings.source in {"ollama", "hybrid"}:
            bundled = settings.source == "hybrid" and settings.hybrid_local_source == "bundled"
            if bundled:
                client = LocalLLMClient(router=router)
            else:
                client = LocalLLMClient(
                    api_base=settings.api_base,
                    model_name=settings.model,
                    router=router,
                    dialect="ollama",
                    supports_images=settings.supports_images,
                )
            cloud = None
            if settings.source == "hybrid":
                key = GupkaCommanderApp._openrouter_key()
                if key and settings.cloud_supports_images:
                    cloud = LocalLLMClient(
                        model_name=settings.cloud_model,
                        router=router,
                        dialect="openrouter",
                        api_key=key,
                        supports_images=True,
                    )
            return client, "hybrid_bundled" if bundled else settings.source, cloud
        if settings.source == "openrouter":
            client = LocalLLMClient(
                model_name=settings.model,
                router=router,
                dialect="openrouter",
                api_key=GupkaCommanderApp._openrouter_key(),
                supports_images=settings.supports_images,
            )
            return client, "openrouter", None
        return LocalLLMClient(router=router), "bundled", None

    def _hybrid_clients(self) -> tuple[LocalLLMClient | None, LocalLLMClient | None]:
        """Вложения требуют разового согласия, текстовые шаги — разрешения профиля."""
        if self._model_source not in {"hybrid", "hybrid_bundled"}:
            return None, None
        try:
            path = get_config_path("settings.json")
            settings = parse_local_model_settings(json.loads(path.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            return None, None
        key = self._openrouter_key()
        if not key or settings.source != "hybrid":
            return None, None
        cloud = self._cloud_vision_client or LocalLLMClient(
            model_name=settings.cloud_model, dialect="openrouter", api_key=key,
            supports_images=False,
        )
        return cloud, cloud if settings.hybrid_cloud_text else None

    @staticmethod
    def _openrouter_key() -> str:
        """Читает ключ из среды или отдельного файла профиля."""
        key = os.getenv("OPENROUTER_API_KEY", "").strip()
        if key:
            return key
        try:
            lines = (get_data_root() / ".env").read_text(encoding="utf-8-sig").splitlines()
        except (OSError, UnicodeError):
            return ""
        for line in lines:
            name, _, value = line.partition("=")
            if name.strip() == "OPENROUTER_API_KEY":
                value = value.strip()
                if len(value) >= 2 and value[0] in "\"'" and value[0] == value[-1]:
                    return value[1:-1].strip()
                return value
        return ""

    @staticmethod
    def _load_ui_settings() -> dict[str, Any]:
        """Безопасно читает секцию `ui` из config/settings.json."""
        try:
            path = get_config_path("settings.json")
            if not path.is_file():
                return {}
            data = json.loads(path.read_text(encoding="utf-8"))
            ui_cfg = data.get("ui", {}) if isinstance(data, dict) else {}
            return ui_cfg if isinstance(ui_cfg, dict) else {}
        except Exception as exc:
            logger.debug("Ошибка чтения настроек интерфейса: %s", exc)
            return {}

    def _apply_ui_settings(self) -> None:
        """Применяет докинг, монитор, тему и backdrop из settings.json к SpotlightBar."""
        ui_cfg = self._load_ui_settings()
        if not ui_cfg:
            return
        bar = self.spotlight_bar
        setters: tuple[tuple[str, str], ...] = (
            ("set_theme_mode", "theme"),
            ("set_backdrop_type", "backdrop"),
            ("set_target_monitor", "target_monitor"),
            ("set_dock_position", "dock_position"),
        )
        self._applying_ui_settings = True
        try:
            for method_name, key in setters:
                value = ui_cfg.get(key)
                if value is None or not hasattr(bar, method_name):
                    continue
                try:
                    getattr(bar, method_name)(value)
                except Exception as exc:
                    logger.debug("Не удалось применить ui.%s=%r: %s", key, value, exc)
        finally:
            self._applying_ui_settings = False

    @property
    def spotlight(self) -> SpotlightBar:
        """Алиас для spotlight_bar для совместимости со спецификацией координатора."""
        return self.spotlight_bar

    def _connect_signals(self) -> None:
        """Связывание сигналов и слотов между ядром, голосом и интерфейсом."""
        # Мост голоса и фонового воркера -> GUI
        self.voice_bridge.transcription_received.connect(self.handle_transcription)
        self.voice_bridge.tagged_transcription_received.connect(self._handle_tagged_transcription)
        self.voice_bridge.state_changed.connect(self.spotlight_bar.set_pipeline_state)
        self.voice_bridge.state_changed.connect(self.tray_manager.set_state)
        self.voice_bridge.audio_level_received.connect(self._on_ui_audio_level)
        self.voice_bridge.chat_message_requested.connect(self._ui_add_chat_message)
        self.voice_bridge.traced_response_requested.connect(self._ui_traced_response)
        self.voice_bridge.traced_stream_started.connect(self._ui_begin_traced_stream)
        self.voice_bridge.input_clear_requested.connect(self._ui_clear_input)
        self.voice_bridge.stream_card_started.connect(self._ui_begin_stream_card)
        self.voice_bridge.stream_chunk_received.connect(self._ui_on_stream_chunk)
        self.voice_bridge.stream_card_finished.connect(self._ui_finish_stream_card)
        self.voice_bridge.agent_step_received.connect(self._ui_on_agent_step)
        self.voice_bridge.agent_progress_changed.connect(self._ui_on_agent_progress)
        self.voice_bridge.agent_pause_available.connect(self._ui_on_agent_pause_available)
        self.voice_bridge.context_chips_refresh_requested.connect(self._refresh_context_chips)

        if isinstance(self.spotlight_bar, SpotlightBar):
            self.voice_bridge.quick_result.connect(self.spotlight_bar.show_quick_result)
            self.voice_bridge.compact_history.connect(self._ui_compact_history)
            self.spotlight_bar.visibility_changed.connect(self._offer_startup_resume)
        if hasattr(self.tray_manager, "release_vram_triggered"):
            self.tray_manager.release_vram_triggered.connect(self._release_vram)

        # SpotlightBar -> Выполнение команд и быстрые действия панели
        self.spotlight_bar.command_submitted.connect(self._handle_submitted_command)
        if hasattr(self.spotlight_bar, "attachment_submitted"):
            self.spotlight_bar.attachment_submitted.connect(self._submit_attachment)
        if hasattr(self.spotlight_bar, "abort_requested"):
            self.spotlight_bar.abort_requested.connect(self._on_agent_abort_requested)
        if hasattr(self.spotlight_bar, "pause_toggled_requested"):
            self.spotlight_bar.pause_toggled_requested.connect(self._on_agent_pause_toggled)
        if hasattr(self.spotlight_bar, "mute_toggled_requested"):
            self.spotlight_bar.mute_toggled_requested.connect(self._on_spotlight_mute_toggled)
        if hasattr(self.spotlight_bar, "settings_requested"):
            self.spotlight_bar.settings_requested.connect(self.open_settings_dialog)
        if hasattr(self.spotlight_bar, "scenarios_requested"):
            self.spotlight_bar.scenarios_requested.connect(self.open_scenarios_dialog)
        if hasattr(self.spotlight_bar, "dock_position_changed"):
            self.spotlight_bar.dock_position_changed.connect(self._on_dock_position_changed)

        # Горячие клавиши -> Видимость SpotlightBar
        self.hotkey_manager.hotkey_pressed.connect(self.spotlight_bar.toggle_visibility)

        # Системный трей -> Действия
        self.tray_manager.show_hide_triggered.connect(self.spotlight_bar.toggle_visibility)
        self.tray_manager.mute_toggled.connect(self.handle_mute_toggled)
        if hasattr(self.tray_manager, "models_triggered"):
            self.tray_manager.models_triggered.connect(self.open_dependency_manager)
        if hasattr(self.tray_manager, "settings_triggered"):
            self.tray_manager.settings_triggered.connect(self.open_settings_dialog)
        if hasattr(self.tray_manager, "memory_triggered"):
            self.tray_manager.memory_triggered.connect(self.open_memory_dialog)
        if hasattr(self.tray_manager, "scenarios_triggered"):
            self.tray_manager.scenarios_triggered.connect(self.open_scenarios_dialog)
        self.tray_manager.quit_requested.connect(self.shutdown)

        # Корректное завершение при закрытии приложения
        self._app.aboutToQuit.connect(self.shutdown)

    def _release_vram(self) -> None:
        if self.model_lifecycle and self.model_lifecycle.release_idle():
            self.voice_bridge.quick_result.emit("Выгружаю локальную модель")
        else:
            self.voice_bridge.quick_result.emit("Модель занята или уже выгружена")

    def _on_ui_audio_level(self, level: float) -> None:
        """Передаёт амплитуду микрофона в SpotlightBar (SpongePore + Waveform) или mock."""
        if isinstance(self.spotlight_bar, SpotlightBar):
            self.spotlight_bar.set_audio_level(level)
            return
        waveform = getattr(self.spotlight, "waveform", None)
        if waveform is not None and hasattr(waveform, "set_audio_level"):
            waveform.set_audio_level(level)

    def _on_dock_position_changed(self, position: str) -> None:
        """Сохраняет выбранную позицию докинга в config/settings.json."""
        if self._applying_ui_settings:
            return
        clean_pos = str(position).strip().lower()
        if not clean_pos:
            return
        try:
            path = get_config_path("settings.json")
            data: dict[str, Any] = {}
            if path.is_file():
                loaded = json.loads(path.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    data = loaded
            ui_cfg = data.get("ui")
            if not isinstance(ui_cfg, dict):
                ui_cfg = {}
                data["ui"] = ui_cfg
            if ui_cfg.get("dock_position") == clean_pos:
                return
            ui_cfg["dock_position"] = clean_pos
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        except Exception as exc:
            logger.debug("Не удалось сохранить ui.dock_position=%r: %s", clean_pos, exc)

    @staticmethod
    def _is_own_or_ignored_window_title(title: str) -> bool:
        """Отсеивает пустые, служебные заголовки и окна самого GupkaCommander."""
        clean = title.strip()
        if not clean:
            return True
        lower = clean.lower()
        if lower.startswith("gupkacommander"):
            return True
        return clean in {"Program Manager", "Default IME", "MSCTFIME UI"}

    def _get_active_window_title(self) -> str | None:
        """Возвращает заголовок активного окна Windows, пропуская GupkaCommander."""
        if os.name != "nt" or not hasattr(ctypes, "windll"):
            return None
        try:
            user32 = ctypes.windll.user32
            own_hwnd: int | None = None
            if (
                hasattr(self.spotlight_bar, "testAttribute")
                and self.spotlight_bar.testAttribute(Qt.WidgetAttribute.WA_WState_Created)
                and hasattr(self.spotlight_bar, "winId")
            ):
                raw_id = self.spotlight_bar.winId()
                if isinstance(raw_id, int):
                    own_hwnd = raw_id

            hwnd = user32.GetForegroundWindow()
            visited: set[int] = set()
            for _ in range(20):
                if not isinstance(hwnd, int) or hwnd <= 0 or hwnd in visited:
                    break
                visited.add(hwnd)

                is_visible = True
                if len(visited) > 1 and hasattr(user32, "IsWindowVisible"):
                    vis_res = user32.IsWindowVisible(hwnd)
                    if isinstance(vis_res, (int, bool)):
                        is_visible = bool(vis_res)

                if is_visible and (own_hwnd is None or hwnd != own_hwnd):
                    buf = ctypes.create_unicode_buffer(256)
                    copied = user32.GetWindowTextW(hwnd, buf, 256)
                    raw_title = (
                        buf.value[:copied] if isinstance(copied, int) and copied > 0 else buf.value
                    )
                    title = str(raw_title).strip()
                    if not self._is_own_or_ignored_window_title(title):
                        return title if len(title) <= 32 else f"{title[:31]}…"

                if not hasattr(user32, "GetWindow"):
                    break
                hwnd = user32.GetWindow(hwnd, 2)
        except Exception as exc:
            logger.debug("Не удалось получить заголовок активного окна Win32: %s", exc)
        return None

    def _refresh_context_chips(self) -> None:
        """Обновляет контекстные чипы SpotlightBar (память, монитор, активное окно, голос)."""
        if not hasattr(self.spotlight_bar, "update_context_chips"):
            return
        if not self._is_gui_thread():
            self.voice_bridge.context_chips_refresh_requested.emit()
            return

        memory_count = 0
        try:
            facts = self.memory_manager.list_facts()
            notes = self.memory_manager.list_notes(only_active=True)
            facts_len = len(facts) if isinstance(facts, (dict, list, tuple, set)) else 0
            notes_len = len(notes) if isinstance(notes, (dict, list, tuple, set)) else 0
            memory_count = facts_len + notes_len
        except Exception as exc:
            logger.debug("Ошибка подсчёта записей памяти для чипов: %s", exc)

        monitor_label: str | None = None
        dock_mgr = getattr(self.spotlight_bar, "dock_manager", None)
        last_geom = getattr(dock_mgr, "last_geometry", None) if dock_mgr is not None else None
        if (
            last_geom is not None
            and hasattr(last_geom, "monitor_index")
            and hasattr(last_geom, "dpi_scale")
        ):
            dpi_pct = int(round(float(last_geom.dpi_scale) * 100))
            monitor_label = f"Мон. {int(last_geom.monitor_index) + 1} · {dpi_pct}%"
        else:
            ui_cfg = self._load_ui_settings()
            target_mon = str(ui_cfg.get("target_monitor", "auto")).strip()
            monitor_label = "Авто" if target_mon.lower() == "auto" else f"Мон. {target_mon}"

        active_app = self._get_active_window_title()

        is_muted = False
        try:
            if hasattr(self.tray_manager, "is_muted"):
                is_muted = bool(self.tray_manager.is_muted())
        except Exception:
            is_muted = False

        voice_active = bool(self.enable_voice) and not is_muted
        voice_mode = "Голос" if voice_active else "Без звука"
        if voice_active and getattr(self.voice_pipeline, "push_to_talk", False) is True:
            voice_mode = "По клавише"
        if voice_active and getattr(self.voice_pipeline, "wake_phrase_enabled", False) is True:
            voice_mode = "По фразе или клавише" if voice_mode == "По клавише" else "По фразе"

        try:
            self.spotlight_bar.update_context_chips(
                monitor_label=monitor_label,
                active_app=active_app,
                memory_count=memory_count,
                voice_mode=voice_mode,
                voice_active=voice_active,
            )
        except Exception as exc:
            logger.debug("Ошибка обновления контекстных чипов: %s", exc)

    def _on_agent_abort_requested(self) -> None:
        """Кнопка «Esc · Стоп» в AgentMiniBar: экстренно прерывает автономного агента."""
        try:
            self.failsafe_monitor.trigger_abort("UI stop button")
            self._stop_aborted_audio()
        except Exception as exc:
            logger.warning("Не удалось инициировать прерывание из UI: %s", exc)

    def _on_agent_pause_toggled(self) -> None:
        """Меняет запрос паузы только у текущей задачи."""
        with self._execution_lock:
            control = self._agent_pause
            if control is None or self.failsafe_monitor.is_interrupted() is True:
                return
            if control.requested:
                self._restore_paused_task_focus(control.target)
            requested = control.toggle()
        self.spotlight_bar.set_agent_pause_requested(requested)

    def _restore_paused_task_focus(self, target: WindowIdentity | None) -> None:
        if target is None or win32gui.GetForegroundWindow() != int(self.spotlight_bar.winId()):
            return
        if self.os_controller.window_identity(target[0]) == target:
            self.os_controller.focus_window_handle(target[0])

    def _ui_on_agent_pause_available(self, available: bool) -> None:
        """Обновляет состояние кнопки паузы в потоке интерфейса."""
        if hasattr(self.spotlight_bar, "set_agent_pause_available"):
            self.spotlight_bar.set_agent_pause_available(available)

    def _stop_aborted_audio(self) -> None:
        interrupted = self.failsafe_monitor.is_interrupted() is True
        if interrupted and not self._abort_audio_handled:
            if isinstance(self.voice_pipeline, VoicePipeline):
                self.voice_pipeline.cancel_voice_capture()
            self.voice_pipeline.stop_speaking()
        self._abort_audio_handled = interrupted

    def _ui_on_agent_step(self, event: object) -> None:
        """Слот главного потока: отображает StepCard шага ReAct в ChatDrawer."""
        if not isinstance(event, AgentStepEvent):
            return
        drawer = getattr(self.spotlight_bar, "chat_drawer", None)
        if callable(drawer):
            drawer = drawer()
        if drawer is None or not hasattr(drawer, "add_step_card"):
            return
        existing = self._agent_step_cards.get(event.step_index)
        if existing is not None and hasattr(existing, "update_status"):
            existing.update_status(
                str(event.status), duration_ms=int(event.duration_ms), details=event.detail
            )
            return
        self._agent_step_cards[event.step_index] = drawer.add_step_card(
            step_index=event.step_index,
            title=event.title,
            engine=str(event.engine),
            status=str(event.status),
            duration_ms=int(event.duration_ms),
            detail=event.detail,
        )

    def _ui_on_agent_progress(
        self, active: bool, step_index: int, max_steps: int, title: str, engine: str
    ) -> None:
        """Слот главного потока: переключает SpotlightBar между Deck и AgentMiniBar."""
        if not hasattr(self.spotlight_bar, "set_agent_progress"):
            return
        try:
            if type(self.spotlight_bar) is SpotlightBar and self._async_execution:
                self.spotlight_bar.set_task_progress(
                    active, step_index, max_steps, title, engine, goal=self._task_goal
                )
            else:
                self.spotlight_bar.set_agent_progress(active, step_index, max_steps, title, engine)
        except Exception as exc:
            logger.debug("Ошибка обновления AgentMiniBar: %s", exc)

    def _emit_agent_step(self, event: AgentStepEvent) -> None:
        """Потокобезопасная доставка события шага ReAct в GUI (карточка и мини-бар)."""
        self.voice_bridge.agent_step_received.emit(event)
        self.voice_bridge.agent_progress_changed.emit(
            True, event.step_index, event.max_steps, event.title, str(event.engine)
        )

    def _emit_agent_inactive(self) -> None:
        """Возвращает SpotlightBar из режима AgentMiniBar в полноценный Deck."""
        self.voice_bridge.agent_progress_changed.emit(False, 0, 0, "", "")

    def _handle_tagged_transcription(self, text: str, generation: int) -> None:
        """Отбрасывает результат, отменённый до его доставки в интерфейс."""
        self._stop_aborted_audio()
        if isinstance(self.voice_pipeline, VoicePipeline):
            if self.voice_pipeline.accepts_transcription(generation):
                self.handle_transcription(text)

    def _on_voice_state_changed(self, state: PipelineState) -> None:
        """Коллбэк из фонового потока VoicePipeline при смене состояния."""
        state_str = state.value if hasattr(state, "value") else str(state)
        self.voice_bridge.state_changed.emit(state_str)

    def _on_audio_level(self, level: float) -> None:
        """Коллбэк из фонового потока VoicePipeline при обновлении громкости входящего звука."""
        self.voice_bridge.audio_level_received.emit(level)

    def _is_gui_thread(self) -> bool:
        """Возвращает True, если вызов выполняется в главном GUI-потоке Qt."""
        return QThread.currentThread() == self._app.thread()

    def _ui_add_chat_message(self, role: str, text: str, status: str) -> None:
        """Слот главного потока Qt для добавления карточки сообщения в ChatDrawer."""
        self.spotlight_bar.add_chat_message(role, text, status=status)

    def _ui_compact_history(self, role: str, text: str, status: str) -> None:
        self.spotlight_bar.add_chat_message(role, text, status=status, expand=False)
        if role == "assistant":
            self.spotlight_bar.show_quick_result(text)

    def _ui_traced_response(
        self, text: str, status: str, compact: bool, trace: TaskTrace
    ) -> None:
        if compact:
            self.spotlight_bar.add_chat_message("assistant", text, status=status, expand=False)
            self.spotlight_bar.show_quick_result(text)
            target = self.spotlight_bar._quick_result
        else:
            card = self.spotlight_bar.add_chat_message("assistant", text, status=status)
            target = card._text_label
        if text.strip():
            FirstVisibleResponse(target, lambda: trace.mark("first_visible_response")).watch(target)

    def _ui_clear_input(self) -> None:
        """Слот главного потока Qt для очистки поля ввода SpotlightBar."""
        self.spotlight_bar.clear_input()

    def _emit_chat_message(self, role: str, text: str, status: str = "done") -> None:
        """Потокобезопасное добавление сообщения в ChatDrawer."""
        if role == "assistant" and self._task_trace and type(self.spotlight_bar) is SpotlightBar:
            trace = self._task_trace
            if self._is_gui_thread():
                self._ui_traced_response(text, status, self._compact_task, trace)
            else:
                self.voice_bridge.traced_response_requested.emit(
                    text, status, self._compact_task, trace
                )
            return
        if self._compact_task and type(self.spotlight_bar) is SpotlightBar:
            self.voice_bridge.compact_history.emit(role, text, status)
            return
        if self._is_gui_thread():
            self.spotlight_bar.add_chat_message(role, text, status=status)
            return
        self.voice_bridge.chat_message_requested.emit(role, text, status)

    def _emit_clear_input(self) -> None:
        """Потокобезопасная очистка поля ввода SpotlightBar."""
        if self._is_gui_thread():
            self.spotlight_bar.clear_input()
            return
        self.voice_bridge.input_clear_requested.emit()

    def _handle_submitted_command(self, text: str) -> None:
        """Обработчик сигнала SpotlightBar.command_submitted."""
        if self._async_execution:
            self.execute_command_async(text)
            return
        self.execute_command(text)

    def _submit_attachment(self, text: str, path: str) -> None:
        """Чтение файла, проверку модели и запрос выполняет фоновый поток."""
        self.execute_command_async(text, attachment_path=Path(path))

    def _answer_attachment(self, text: str, path: Path) -> str:
        """Отвечает на вопрос о файле без запуска команд из его содержимого."""
        try:
            attachment = load_attachment(path)
        except AttachmentError as exc:
            return str(exc)
        client = self.llm_client
        if client.dialect != "openrouter" and not client.accepts_local_attachment(attachment):
            if self._file_cloud is None:
                return "Модель не принимает этот файл. Проверьте формат, режим и ключ OpenRouter."
            client = self._file_cloud
        if client.dialect == "openrouter":
            if not client.has_cloud_key:
                return "Для отправки файла укажите ключ OpenRouter."
            self.failsafe_monitor.check_abort()
            supported = openrouter_supports_attachment(client.model_name, attachment)
            if supported is None:
                return "Не удалось проверить форматы модели OpenRouter. Файл остался на ПК."
            if not supported:
                return "Модель OpenRouter не поддерживает этот формат. Файл остался на ПК."
            self.failsafe_monitor.check_abort()
            target = ConsentTarget(
                "Отправить файл", f"{path} → OpenRouter ({client.model_name})",
                f"Передать вопрос и файл целиком ({len(attachment.data)} байт) внешней модели?",
                (client.model_name, attachment, text),
            )
            grant = request_consent(target, self._consent_dialog.confirm)
            if not grant or not grant.consume(target, self.failsafe_monitor.is_interrupted()):
                return "Отправка отменена. Файл остался на ПК."
        self.failsafe_monitor.check_abort()
        return self._stream_cognitive_response(text, attachment=attachment, client=client)

    def execute_command_async(
        self, text: str, trace: TaskTrace | None = None, *, scenario: Scenario | None = None,
        attachment_path: Path | None = None,
    ) -> bool:
        """Запускает выполнение команды в фоновом QThread без блокировки GUI.

        Returns:
            True, если фоновый воркер запущен; False, если текст пуст или команда уже выполняется.
        """
        clean_text = (scenario.goal if scenario is not None else text).strip()
        if not clean_text:
            return False

        with self._execution_lock:
            if self._memory_dialog_open or self._scenario_dialog_open:
                return False
            is_busy = self._is_executing_command or (
                self._command_worker is not None and self._command_worker.isRunning()
            )
        if is_busy:
            msg = "Предыдущая операция еще не завершена. Пожалуйста, подождите."
            self._emit_chat_message("assistant", msg, status="error")
            return False

        trace = trace or TaskTrace()
        self.failsafe_monitor.reset_abort()
        self._abort_audio_handled = False
        if type(self.spotlight_bar) is SpotlightBar:
            self.spotlight_bar.show_quick_result("Команда принята")
            if scenario is None and attachment_path is None:
                self.spotlight_bar.restore_target_focus()
        trace.mark("accepted")
        worker = CommandWorker(
            lambda command: self.execute_command(
                command, trace, scenario=scenario, attachment_path=attachment_path
            ),
            clean_text,
            parent=self,
        )
        self._command_worker = worker
        worker.start()
        return True

    def handle_transcription(self, text: str) -> None:
        """
        Обработка голосовой транскрипции на главном потоке Qt.

        Args:
            text: Распознанный текст речи.
        """
        clean_text = text.strip()
        if not clean_text or self._memory_dialog_open or self._scenario_dialog_open:
            return

        trace = TaskTrace()
        trace.mark("transcribed")
        self.spotlight_bar.set_input_text(clean_text)
        if self._async_execution:
            self.execute_command_async(clean_text, trace)
            return
        self.execute_command(clean_text)

    def execute_command(
        self, text: str, trace: TaskTrace | None = None, *, scenario: Scenario | None = None,
        attachment_path: Path | None = None,
    ) -> str:
        """
        Основной цикл исполнения команды пользователя.

        1. Отображает запрос пользователя в карточке ChatDrawer.
        2. Маршрутизирует команду через IntentRouter.
        3. Выполняет действие через OSController, AppFinder, VisionAgent или LocalLLMClient.
        4. Отображает ответ ассистента в ChatDrawer.
        5. Озвучивает ответ через синтезатор речи (TTS).

        Args:
            text: Текст команды.

        Returns:
            str: Текст ответа ассистента.
        """
        clean_text = (scenario.goal if scenario is not None else text).strip()
        if not clean_text:
            return ""

        # Защита от одновременного выполнения команд и реентрантности
        with self._execution_lock:
            if self._memory_dialog_open:
                return "Закройте окно памяти и повторите команду."
            if self._scenario_dialog_open:
                return "Закройте окно сценариев и повторите команду."
            if self._is_executing_command:
                logger.warning("Повторный запрос отклонён: команда выполняется")
                msg = "Предыдущая операция еще не завершена. Пожалуйста, подождите."
                self._emit_chat_message("assistant", msg, status="error")
                return msg
            self._is_executing_command = True
            self._task_trace = trace or TaskTrace()
            self._task_goal = clean_text

        try:
            # Прерываем активное озвучивание предыдущего ответа при поступлении новой команды
            try:
                vp = self.voice_pipeline
                synth = getattr(vp, "_synthesizer", None)
                if (
                    synth is None
                    and hasattr(vp, "synthesizer")
                    and type(vp).__name__ != "VoicePipeline"
                ):
                    synth = getattr(vp, "synthesizer", None)
                if (
                    synth is not None
                    and hasattr(synth, "is_speaking")
                    and synth.is_speaking() is True
                ):
                    synth.stop()
            except Exception as exc:
                logger.debug("Ошибка остановки синтезатора перед новой командой: %s", exc)

            # Сброс флага аварийного прерывания FailSafe перед запуском команды
            try:
                if trace is None:
                    self.failsafe_monitor.reset_abort()
            except Exception as exc:
                logger.debug("Ошибка сброса FailSafe: %s", exc)

            route = self.intent_router.route(clean_text)
            self._compact_task = (
                scenario is None and attachment_path is None
                and route.tier == ExecutionTier.FAST_PATH
            )
            # Добавляем сообщение пользователя в историю
            self._emit_chat_message("user", clean_text, status="done")
            self._emit_clear_input()

            self._current_response_streamed = False
            self._audio_streamed = False

            # Определение намерения для логирования и маршрутизации
            intent_name = str(
                route.intent.value if hasattr(route.intent, "value") else route.intent
            )

            # Логируем шаг пользователя в базу долговременной памяти
            try:
                self.memory_manager.log_turn(role="user", text=clean_text, intent=intent_name)
            except Exception as exc:
                logger.warning("Ошибка логирования хода пользователя в память: %s", exc)

            try:
                # Выполняем команду через маршрутизатор и исполнители
                lease = self.model_lifecycle.reserve() if self.model_lifecycle else nullcontext()
                with lease:
                    self.failsafe_monitor.check_abort()
                    if attachment_path is not None:
                        response_text = self._answer_attachment(clean_text, attachment_path)
                    elif scenario is not None:
                        response_text = self._handle_autonomous_agent(
                            scenario.goal, scenario_hints=scenario.hints
                        )
                    else:
                        response_text = self._dispatch_command(clean_text, route=route)
                    self.failsafe_monitor.check_abort()
            except InterruptedError:
                logger.warning("Исполнение команды прервано пользователем (FailSafe).")
                response_text = "Операция экстренно прервана пользователем (FailSafe)."
                self._current_response_streamed = False
                self._audio_streamed = True
            except DangerousCommandError as exc:
                logger.warning("Попытка выполнения небезопасной команды: %s", exc)
                response_text = f"Команда заблокирована системой безопасности: {exc}"
                self._current_response_streamed = False
            except (ConsentRequiredError, PlannerUnavailableError) as exc:
                response_text = str(exc)
                self._current_response_streamed = False
            except ActionFailedError as exc:
                logger.warning("Действие интерфейса не удалось: %s", exc)
                response_text = f"Не удалось выполнить визуальное действие: {exc}"
                self._current_response_streamed = False
            except Exception as exc:
                logger.error("Ошибка при обработке команды: %s", type(exc).__name__)
                response_text = f"Произошла ошибка при выполнении: {exc}"
                self._current_response_streamed = False

            # Логируем ответ ассистента в базу долговременной памяти
            try:
                self.memory_manager.log_turn(
                    role="assistant", text=response_text, intent=intent_name
                )
            except Exception as exc:
                logger.warning("Ошибка логирования ответа ассистента в память: %s", exc)

            # Добавляем ответ ассистента в историю, если он не был добавлен потоком
            if not self._current_response_streamed:
                if self._pending_apps:
                    self._compact_task = False
                self._emit_chat_message("assistant", response_text, status="done")

            # Озвучиваем ответ через TTS, если не было потокового воспроизведения
            if not self._audio_streamed and self.enable_voice and not self.tray_manager.is_muted():
                try:
                    trace_for_voice = self._task_trace
                    if (
                        "on_playback_started"
                        in inspect.signature(self.voice_pipeline.speak).parameters
                    ):
                        trace_for_voice.mark("first_sentence")
                        self.voice_pipeline.speak(
                            response_text,
                            blocking=False,
                            on_playback_started=lambda: trace_for_voice.mark("first_audio"),
                        )
                    else:
                        self.voice_pipeline.speak(response_text, blocking=False)
                except Exception as exc:
                    logger.warning("Ошибка при воспроизведении ответа через TTS: %s", exc)

            self._current_response_streamed = False
            self._audio_streamed = False
            self._refresh_context_chips()

            self._task_trace.mark("completed")
            return response_text
        finally:
            if self.model_lifecycle and self._async_execution:
                self._emit_agent_inactive()
            with self._execution_lock:
                self._is_executing_command = False
            self._task_trace = None
            self._compact_task = False

    def _dispatch_command(self, text: str, route: RouteResult | None = None) -> str:
        """
        Маршрутизация текстовой команды по специализированным обработчикам.

        Args:
            text: Исходный текст команды.
            route: Опционально предварительно вычисленный результат маршрутизации.

        Returns:
            str: Результат выполнения для пользователя.
        """
        from core.agent.goal_verification import is_driver_check

        if text.casefold().strip().rstrip(".!?") in {"продолжи задачу", "продолжить задачу"}:
            return self._resume_last_task()
        if is_driver_check(text):
            self._pending_apps.clear()
            return self._handle_autonomous_agent(text, remember_goal=True)
        pending, self._pending_apps = self._pending_apps, []
        for index, app in enumerate(pending, 1):
            if text.casefold().strip() in {str(index), app.name.casefold()}:
                self.failsafe_monitor.check_abort()
                return self._open_selected_app(app)
        active_route = route or self.intent_router.route(text)

        tier_result = self._dispatch_by_tier(text, active_route)
        if tier_result is not None:
            return tier_result

        if active_route.intent == Intent.VOLUME_CONTROL:
            return self._handle_volume_control(active_route)

        if active_route.intent == Intent.WINDOW_CONTROL:
            return self._handle_window_control(active_route)

        if active_route.intent == Intent.MEMORY:
            return self._handle_memory_intent(active_route)

        if active_route.intent == Intent.OPEN_URL:
            return self._handle_open_url(active_route, text)

        if active_route.intent == Intent.SEARCH_WEB:
            return self._handle_search_web(active_route)

        if active_route.intent == Intent.RUN_COMMAND:
            return self._handle_run_command(active_route, text)

        if active_route.intent == Intent.OPEN_APP:
            return self._handle_open_app(active_route, text)

        if active_route.intent == Intent.VISION_INTERACT:
            return self._handle_vision_interact(active_route, text)

        if active_route.intent == Intent.UI_AUTOMATION:
            return self._handle_ui_automation(active_route, text)

        return self._handle_ai_cognitive(text)

    def _resolve_last_agent_goal(self) -> str:
        """Возвращает последнюю цель автономного агента из сессии или эпизодической памяти."""
        if self._last_agent_goal.strip():
            return self._last_agent_goal.strip()

        episodes: Any = None
        try:
            list_fn = getattr(self.memory_manager, "list_episodes", None)
            if callable(list_fn):
                try:
                    episodes = list_fn(limit=1)
                except TypeError:
                    episodes = list_fn()
            else:
                recall_fn = getattr(self.memory_manager, "recall_episodes", None)
                if callable(recall_fn):
                    episodes = recall_fn("", limit=1)
        except Exception as exc:
            logger.debug("Ошибка чтения последнего эпизода из памяти: %s", exc)
            return ""

        if isinstance(episodes, list) and episodes:
            first = episodes[0]
            if isinstance(first, dict):
                goal_val = first.get("goal")
                if isinstance(goal_val, str) and goal_val.strip():
                    self._last_agent_goal = goal_val.strip()
                    return self._last_agent_goal
        return ""

    def _is_retry_command(self, text: str, route: RouteResult) -> bool:
        """Определяет, является ли команда русским запросом повтора предыдущей задачи."""
        if bool(route.params.get("is_retry")):
            return True
        is_retry_fn = getattr(self.intent_router, "is_retry_query", None)
        if callable(is_retry_fn):
            try:
                return bool(is_retry_fn(text))
            except Exception:
                return False
        return False

    def _dispatch_by_tier(self, text: str, route: RouteResult) -> str | None:
        """Обрабатывает уровни CASUAL_CHAT и AUTONOMOUS_AGENT; для FAST_PATH возвращает None."""
        if self._is_retry_command(text, route):
            if self._checkpoint_store is not None:
                return self._resume_last_task()
            prev_goal = self._resolve_last_agent_goal()
            if prev_goal:
                retry_prompt = (
                    f"Повторная попытка цели: {prev_goal}. "
                    "Предыдущий способ не сработал — используй альтернативные инструменты: "
                    "click_screen по скриншоту, горячие клавиши press_key или PowerShell."
                )
                return self._handle_autonomous_agent(retry_prompt, remember_goal=False)
            return self._handle_casual_chat(text)

        tier = getattr(route, "tier", ExecutionTier.FAST_PATH)
        if tier == ExecutionTier.CASUAL_CHAT:
            return self._handle_casual_chat(text)
        if tier == ExecutionTier.AUTONOMOUS_AGENT:
            return self._handle_autonomous_agent(text, remember_goal=True)
        return None

    def _offline_casual_chat_reply(self, text: str) -> str:
        """Безопасный ответ для CASUAL_CHAT при оффлайн LLM без запуска поиска в браузере."""
        if self._model_source not in {"bundled", "hybrid_bundled"}:
            return self._external_model_unavailable()
        fallback_engine = getattr(self.llm_client, "fallback_engine", None)
        if fallback_engine is not None and hasattr(fallback_engine, "respond"):
            try:
                reply = fallback_engine.respond(text)
            except Exception as exc:
                logger.debug("Ошибка fallback_engine.respond в CASUAL_CHAT: %s", exc)
                reply = None
            if isinstance(reply, str):
                clean_reply = reply.strip()
                disallowed_prefixes = (
                    "Команда не найдена",
                    "Выполняю поиск",
                    "Локальный ИИ-сервер недоступен",
                )
                if clean_reply and not clean_reply.startswith(disallowed_prefixes):
                    return self._stream_cognitive_response(text)
        return (
            "Локальная модель Qwen3.5 ещё запускается или не установлена. "
            "Подожди пару секунд или проверь «Модели и зависимости»."
        )

    def _external_model_unavailable(self) -> str:
        if self._model_source == "openrouter":
            return "OpenRouter недоступен. Проверьте подключение, API-ключ и имя модели."
        return "Ollama недоступна. Проверьте запуск сервера и модель в настройках."

    def _handle_casual_chat(self, text: str) -> str:
        """Чистый диалог с многоходовой историей без планирования инструментов."""
        if not self._ensure_model_ready():
            return self._offline_casual_chat_reply(text)
        raw_history = (
            []
            if self._model_source == "openrouter"
            else self.memory_manager.build_chat_messages(limit=8)
        )
        history: list[dict[str, str]] | None = None
        if isinstance(raw_history, list):
            if (
                raw_history
                and raw_history[-1].get("role") == "user"
                and raw_history[-1].get("content") == text
            ):
                raw_history = raw_history[:-1]
            history = raw_history or None
        return self._stream_cognitive_response(text, history=history)

    def _ensure_model_ready(self) -> bool:
        if self.model_lifecycle is None:
            return self.llm_client.is_healthy()
        if self.model_lifecycle.status.state != ModelState.READY:
            self.voice_bridge.agent_progress_changed.emit(
                True, 0, 0, "Загружаю и прогреваю локальную модель", "LLM"
            )
        ready = self.model_lifecycle.wait_ready(cancelled=self.failsafe_monitor.is_interrupted)
        if ready and self._task_trace:
            self._task_trace.mark("model_ready")
        return ready

    @staticmethod
    def _accepts_kwarg(fn: Any, kwarg: str) -> bool:
        """Проверяет, принимает ли вызываемый объект именованный аргумент `kwarg`."""
        try:
            sig = inspect.signature(fn)
        except (TypeError, ValueError):
            return True
        return kwarg in sig.parameters or any(
            p.kind == inspect.Parameter.VAR_KEYWORD for p in sig.parameters.values()
        )

    def _prepare_startup_resume(self) -> None:
        """Запоминает безопасную контрольную точку до появления панели."""
        if self._checkpoint_store is None:
            return
        try:
            checkpoint = self._checkpoint_store.latest_unfinished()
        except (OSError, ValueError, sqlite3.Error) as exc:
            logger.warning("Не удалось прочитать незавершённую задачу: %s", exc)
            return
        if checkpoint is not None and checkpoint.state == "ready":
            self._startup_resume_id = checkpoint.run_id

    def _offer_startup_resume(self, visible: bool) -> None:
        """Один раз предлагает продолжение актуальной сохранённой задачи."""
        if not visible or self._startup_resume_id is None or self._checkpoint_store is None:
            return
        resume_id, self._startup_resume_id = self._startup_resume_id, None
        try:
            checkpoint = self._checkpoint_store.latest_unfinished()
        except (OSError, ValueError, sqlite3.Error) as exc:
            logger.warning("Не удалось прочитать незавершённую задачу: %s", exc)
            return
        if checkpoint is None or checkpoint.run_id != resume_id or checkpoint.state != "ready":
            return
        self.spotlight_bar.show_quick_result(
            f"Продолжить задачу? Напишите «Продолжи задачу». Цель: {checkpoint.goal}"
        )

    def _resume_last_task(self) -> str:
        store = self._checkpoint_store
        checkpoint = store.latest_unfinished() if store else None
        if checkpoint is None:
            return "Нет сохранённой задачи для продолжения."
        if checkpoint.state != "ready":
            return (
                "Результат последнего действия неизвестен. Проверьте его и "
                "отправьте команду только на оставшиеся действия."
            )
        return self._handle_autonomous_agent(checkpoint.goal, resume_id=checkpoint.run_id)

    def _handle_autonomous_agent(
        self,
        text: str,
        *,
        remember_goal: bool = True,
        resume_id: str | None = None,
        scenario_hints: tuple[str, ...] | None = None,
    ) -> str:
        """Запускает ReActEngine с живыми StepCard/AgentMiniBar; при недоступной LLM — fallback."""
        if remember_goal and text.strip():
            self._last_agent_goal = text.strip()

        engine = self._ensure_react_engine()
        from core.agent.goal_verification import is_driver_check

        if engine is None or (not is_driver_check(text) and not self._ensure_model_ready()):
            if resume_id is not None:
                return "Продолжение отложено. Локальная модель пока недоступна."
            if scenario_hints is not None:
                return "Сценарий не запущен. Для проверки шагов нужна доступная модель."
            if self._model_source not in {"bundled", "hybrid_bundled"}:
                return self._external_model_unavailable()
            return self._handle_ai_cognitive(text)

        self._agent_step_cards.clear()
        try:
            if type(engine) is ReActEngine and (
                self._task_trace or resume_id or scenario_hints is not None
            ):
                pause = TaskPause() if self._async_execution and not is_driver_check(text) else None
                if pause is not None:
                    with self._execution_lock:
                        self._agent_pause = pause
                    self.voice_bridge.agent_pause_available.emit(True)
                result = engine.run_task(
                    text,
                    on_step_event=self._emit_agent_step,
                    on_timing=self._task_trace.mark if self._task_trace else None,
                    resume_id=resume_id,
                    resume_confirmed=resume_id is not None,
                    scenario_hints=scenario_hints or (),
                    pause_control=pause,
                )
                if result.status == "succeeded" and result.evidence and result.steps:
                    self._scenario_candidate = (text, result.steps)
                if self._task_trace:
                    self._task_trace.mark(result.status)
                if result.evidence and result.evidence.detail not in result.summary:
                    return f"{result.summary}\n\nПроверено: {result.evidence.detail}"
                return result.summary
            return engine.run(text, on_step_event=self._emit_agent_step)
        finally:
            with self._execution_lock:
                self._agent_pause = None
            self.voice_bridge.agent_pause_available.emit(False)
            self._emit_agent_inactive()

    def _handle_memory_intent(self, params: dict[str, Any] | RouteResult) -> str:
        """
        Диспетчер команд долговременной памяти для быстрого исполнения (< 15 мс).

        Args:
            params: Параметры намерения (словарь параметров или экземпляр RouteResult).

        Returns:
            str: Результат операции для вывода пользователю и голосового ответа.
        """
        p = params.params if isinstance(params, RouteResult) else params
        action = str(p.get("action", ""))

        if action in ("store_fact", "save_fact", "store_user_fact"):
            key = str(p.get("key", "")).strip()
            val = str(p.get("value", "")).strip()
            cat = str(p.get("category", "general")).strip()
            if not key or not val:
                return "Не удалось определить ключ или значение факта."
            self.memory_manager.set_fact(key, val, category=cat)
            return f"Запомнил: {key} — это {val}."

        if action in ("retrieve_facts", "list_facts", "retrieve_user_facts"):
            cat_filter = str(p.get("category", "")).strip() or None
            facts = self.memory_manager.list_facts(category=cat_filter)
            if not facts:
                return "Я пока ничего о вас не помню."
            items = [f"{k}: {v}" for k, v in facts.items()]
            return "Вот что я о вас помню: " + "; ".join(items) + "."

        if action in ("add_note", "create_note", "add_user_note"):
            content = str(p.get("content", "")).strip()
            if not content:
                return "Текст заметки не может быть пустым."
            note_id = self.memory_manager.add_note(content)
            return f"Заметка #{note_id} сохранена: {content}."

        if action in ("list_notes", "list_user_notes"):
            query_str = str(p.get("query", "")).strip() or None
            notes = self.memory_manager.list_notes(only_active=True, query=query_str)
            if not notes:
                return "У вас нет активных заметок."
            preview = [f"#{n['id']} {n['content']}" for n in notes[:5]]
            total = len(notes)
            count_str = f" ({total})" if total > 1 else ""
            return f"Ваши заметки{count_str}: " + "; ".join(preview) + "."

        if action in ("complete_note", "complete_user_note", "close_note"):
            note_id = int(p.get("note_id", 0))
            if note_id <= 0:
                return "Не указан номер заметки."
            ok = self.memory_manager.complete_note(note_id)
            return (
                f"Заметка #{note_id} отмечена как выполненная."
                if ok
                else f"Заметка #{note_id} не найдена."
            )

        if action in ("delete_note", "delete_user_note"):
            note_id = int(p.get("note_id", 0))
            return self._delete_note_with_consent(note_id)

        return "Команда памяти не распознана."

    def _delete_note_with_consent(self, note_id: int) -> str:
        if note_id <= 0:
            return "Не указан номер заметки."
        original = self.memory_manager.note_for_deletion(note_id)
        if original is None:
            return f"Заметка #{note_id} не найдена."
        target = self._note_consent_target(note_id, original)
        grant = request_consent(target, self._consent_dialog.confirm)
        current = self.memory_manager.note_for_deletion(note_id) if grant else None
        if grant is None or current is None or not grant.consume(
            self._note_consent_target(note_id, current), self.failsafe_monitor.is_aborted()
        ):
            return "Удаление заметки остановлено. Требуется подтверждение актуальной заметки."
        self.failsafe_monitor.check_abort()
        if not self.memory_manager.delete_note(note_id, expected=current):
            return "Заметка изменилась. Удаление остановлено."
        return f"Заметка #{note_id} удалена."

    @staticmethod
    def _note_consent_target(note_id: int, state: tuple[str, str, str]) -> ConsentTarget:
        content, _, _ = state
        return ConsentTarget(
            "Удалить заметку",
            f"#{note_id} · {content[:100]}",
            "Заметка будет удалена из локальной памяти.",
            (note_id, *state),
        )

    def _handle_volume_control(self, route: RouteResult) -> str:
        """Обработка команд управления системной громкостью."""
        action = route.params.get("action", route.target)
        if action == "up":
            self.os_controller.volume_up()
            return "Громкость увеличена."
        if action == "down":
            self.os_controller.volume_down()
            return "Громкость уменьшена."
        if action == "mute":
            self.os_controller.volume_mute()
            return "Звук переключен."
        if action == "set":
            val = route.params.get("value", 50)
            return f"Громкость установлена на {val}%."
        self.os_controller.volume_up()
        return "Громкость изменена."

    def _handle_window_control(self, route: RouteResult) -> str:
        """Обработка команд управления окнами Windows."""
        action = route.params.get("action", route.target)
        target = str(route.params.get("target_window", ""))
        if action == "minimize":
            self.os_controller.minimize_window(target)
            return "Окно свернуто."
        if action == "maximize":
            self.os_controller.maximize_window(target)
            return "Окно развернуто."
        if action == "close":
            return self._close_window_with_consent(target)
        if action == "restore":
            self.os_controller.focus_window(target)
            return "Окно восстановлено."
        if action == "minimize_all":
            self.os_controller.minimize_window("")
            self.os_controller.minimize_all()
            return "Все окна свернуты."
        return f"Выполнено действие с окном: {action}."

    def _close_window_with_consent(self, title: str) -> str:
        original = self.os_controller.window_for_closing(title)
        if original is None:
            return "Укажите точный заголовок окна, которое нужно закрыть."
        grant = request_consent(self._window_consent_target(original), self._consent_dialog.confirm)
        current = self.os_controller.window_for_closing(title) if grant else None
        if grant is None or current is None or not grant.consume(
            self._window_consent_target(current), self.failsafe_monitor.is_aborted()
        ):
            return "Закрытие остановлено. Требуется подтверждение актуального окна."
        self.failsafe_monitor.check_abort()
        if self.os_controller.close_confirmed_window(current):
            return f"Отправлен запрос закрыть окно «{current[4]}»."
        return "Окно изменилось или стало недоступно. Закрытие остановлено."

    @staticmethod
    def _window_consent_target(state: WindowIdentity) -> ConsentTarget:
        return ConsentTarget(
            "Закрыть окно",
            state[4],
            "Приложение может запросить сохранение изменений.",
            state,
        )

    def _handle_open_url(self, route: RouteResult, raw_text: str) -> str:
        """Обработка открытия веб-адресов и алиасов сайтов."""
        lower = raw_text.lower().strip()
        alias_url = self.os_controller.resolve_alias(lower)
        if alias_url is not None:
            self.os_controller.open_alias(lower)
            return f"Открываю веб-сайт: {lower}"

        alias = route.params.get("alias") or route.params.get("fuzzy_alias")
        if alias:
            alias_url = self.os_controller.resolve_alias(alias)
            if alias_url is not None:
                self.os_controller.open_alias(alias)
                return f"Открываю веб-сайт: {alias}"

        url = route.params.get("url") or route.target
        self.os_controller.open_url(url)
        return f"Открываю веб-сайт: {url}"

    def _handle_search_web(self, route: RouteResult) -> str:
        """Обработка поисковых запросов в интернете."""
        query = str(route.params.get("query", route.target))
        engine = str(route.params.get("engine", "google"))
        if engine == "google":
            self.os_controller.search(query)
        else:
            self.os_controller.search(query, engine=engine)
        return f"Ищу в интернете: {query}"

    def _handle_run_command(self, route: RouteResult, raw_text: str) -> str:
        """Обработка запуска терминала и выполнения консольных команд."""
        lower = raw_text.lower().strip()
        cmd = str(route.params.get("command", route.target))
        terminal_keywords = ("терминал", "консоль", "открой терминал", "запусти терминал")
        if lower in terminal_keywords or cmd in ("", "terminal"):
            self.os_controller.open_terminal()
            return "Окно терминала запущено."
        self._check_shell_command(cmd)
        code, stdout, stderr = self.os_controller.run_command(cmd)
        if code == 0:
            preview = stdout.strip()[:100] if stdout.strip() else "успешно"
            return f"Команда выполнена: {preview}"
        return f"Команда завершилась с ошибкой: {stderr.strip()[:100]}"

    @staticmethod
    def _check_shell_command(command: str) -> None:
        safe, _ = ShellExecutor().is_safe_command(command)
        if not safe:
            raise DangerousCommandError("Обнаружен деструктивный шаблон.")
        if not has_bound_shell_effect(command):
            raise DangerousCommandError("Доступны простые команды чтения без записи.")

    def _handle_open_app(self, route: RouteResult, raw_text: str = "") -> str:
        """Обработка запуска установленных приложений через AppFinder с fallback к AI."""
        target = str(route.target or route.params.get("app", ""))
        found_apps = self.app_finder.find(target, threshold=60.0)
        if not found_apps and "raw_target" in route.params:
            found_apps = self.app_finder.find(str(route.params["raw_target"]), threshold=60.0)

        if found_apps:
            candidates = list({app.name.casefold(): app for app in found_apps[:5]}.values())
            exact = next(
                (app for app in candidates if app.name.casefold() == target.casefold()), None
            )
            if exact or len(candidates) == 1:
                return self._open_selected_app(exact or candidates[0])
            try:
                settings = json.loads(get_config_path("settings.json").read_text(encoding="utf-8"))
                llm_settings = settings["models"]["llm"]
                enabled = isinstance(llm_settings, dict) and llm_settings.get("jev_routing") is True
            except (KeyError, OSError, ValueError, TypeError):
                enabled = False
            self.failsafe_monitor.check_abort()
            suggested = (
                suggest_application(
                    target, [app.name for app in candidates],
                    abort_event=self.failsafe_monitor.abort_event,
                )
                if enabled else None
            )
            self.failsafe_monitor.check_abort()
            if suggested is not None:
                candidates.insert(0, candidates.pop(suggested))
            self._pending_apps = candidates
            choices = ", ".join(f"{i}. {app.name}" for i, app in enumerate(candidates, 1))
            return f"Какое приложение открыть? Введите номер или название: {choices}"

        if self.llm_client.is_healthy():
            query_for_llm = raw_text.strip() or route.query.strip() or target
            logger.info(
                "Приложение '%s' не найдено, передача запроса когнитивному ядру: %s",
                target,
                query_for_llm,
            )
            return self._handle_ai_cognitive(query_for_llm)

        return f"Приложение '{target}' не найдено на устройстве."

    def _open_selected_app(self, app: AppInfo) -> str:
        self.failsafe_monitor.check_abort()
        if self._launch_app(app.path):
            from core.agent.goal_verification import verify_app_window

            evidence = verify_app_window(self.os_controller, app.path, self.failsafe_monitor)
            if evidence:
                return f"Запущено приложение: {app.name}. {evidence.detail}"
            return f"Запрос на запуск отправлен. Окно {app.name} пока не подтверждено."
        return f"Не удалось запустить приложение: {app.name}"

    def _handle_vision_interact(self, route: RouteResult, raw_text: str) -> str:
        """Обработка визуальных действий с интерфейсом (Vision Grounding)."""
        action = str(route.params.get("action", ""))
        if action == "inspect_screen":
            info = self.vision_agent.inspect_screen()
            return (
                f"Анализ экрана выполнен: {info['width']}x{info['height']}, dhash: {info['dhash']}."
            )

        if action == "type_text":
            text_to_type = str(route.params.get("text", route.target))
            self.vision_agent.type_text(text_to_type)
            return f"Введен текст: {text_to_type}"

        if action == "click_screen":
            if unbound_effect("run_command", {"command": raw_text}, ""):
                return "Нажатие остановлено. Укажите точное имя элемента и окно."
            if "x" in route.params and "y" in route.params:
                x = int(route.params["x"])
                y = int(route.params["y"])
                self.vision_agent.click_at(x, y)
                return f"Выполнен клик по координатам ({x}, {y})."

            frame_info = self.vision_agent.inspect_screen()
            image_b64 = str(frame_info.get("image_b64") or "")
            planned = self.llm_client.plan_actions(raw_text, image_b64=image_b64)
            if planned:
                return self._execute_planned_actions(planned, goal=raw_text)
            return f"Цель для клика '{route.target}' не найдена на экране."

        return f"Выполнено визуальное действие: {action}."

    def _handle_ui_automation(self, route: RouteResult, raw_text: str) -> str:
        """Обработка команд управления интерфейсом через UI Automation с Vision Fallback.

        Args:
            route: Результат маршрутизации намерения пользователя.
            raw_text: Исходный текст команды.

        Returns:
            str: Результат выполнения действия для пользователя.
        """
        action = str(route.params.get("action", "click"))
        elem = str(route.params.get("element_name", route.target))
        win = route.params.get("window_title") or None
        txt = str(route.params.get("text", ""))

        if action in ("click", "click_element"):
            if unbound_effect("click_ui_element", {"element_name": f"{elem} {raw_text}"}, ""):
                return self._click_ui_with_consent(elem, win)
            if self.uia_manager.click_element(elem, window_title=win):
                target_str = f"'{elem}'" + (f" в окне '{win}'" if win else "")
                return f"Нажат элемент {target_str}."

            if win and self.uia_manager.find_window(win, fuzzy=False) is None:
                return f"Окно «{win}» не найдено. Укажите точный заголовок окна."
            logger.info("Элемент '%s' не найден в UIA. Каскадный переход на VisionAgent.", elem)
            return self._fallback_click_with_vision(elem, raw_text)

        if action in ("type", "type_text", "type_into_element"):
            before = self.uia_manager.read_element_value(elem, window_title=win)
            if self.uia_manager.type_into_element(elem, txt, window_title=win):
                if not verify_text_entry(
                    lambda: self.uia_manager.read_element_value(elem, window_title=win),
                    before,
                    txt,
                    self.failsafe_monitor,
                ):
                    return (
                        f"Ввод отправлен в поле «{elem}». Прочитать ожидаемое значение не удалось."
                    )
                target_str = f"'{elem}'" + (f" в окне '{win}'" if win else "")
                return f"Введен текст '{txt}' в поле {target_str}."

            return f"Поле «{elem}» недоступно. Укажите окно или уточните название поля."

        if action in ("set_toggle", "toggle", "check", "uncheck"):
            state = route.params.get("state")
            if state is None:
                state = txt.lower() in ("true", "1", "yes", "on", "вкл")
            ok = self.uia_manager.set_toggle_state(elem, bool(state), window_title=win)
            state_text = "включен" if state else "отключен"
            if ok:
                target_str = f"'{elem}'" + (f" в окне '{win}'" if win else "")
                return f"Переключатель {target_str} {state_text}."
            return f"Не удалось переключить элемент '{elem}'."

        if action == "inspect":
            count = len(self.uia_manager.inspect_window_elements(window_title=win))
            return f"Найдено {count} интерактивных элементов UI Automation."

        return f"Выполнено действие UI Automation: {action}."

    def _fallback_click_with_vision(self, elem_name: str, raw_text: str) -> str:
        """Каскадный резервный клик через VisionAgent при отсутствии элемента в дереве UIA."""
        logger.info("Вызов VisionAgent для элемента '%s' (fallback).", elem_name)
        try:
            image_b64 = ""
            try:
                frame_info = self.vision_agent.inspect_screen()
                image_b64 = str(frame_info.get("image_b64") or "")
            except Exception as exc:
                logger.warning("Не удалось получить снимок экрана: %s", exc)

            if not image_b64:
                return f"Элемент '{elem_name}' не найден на экране через визуальный анализ."

            target_x: int | None = None
            target_y: int | None = None

            query = raw_text or f"кликни {elem_name}"
            planned = self.llm_client.plan_actions(query, image_b64=image_b64)
            for act in planned:
                if act.get("tool") == "click_screen":
                    coords = act.get("parameters", {})
                    if "x" in coords and "y" in coords:
                        target_x = int(coords["x"])
                        target_y = int(coords["y"])
                        break

            if target_x is None or target_y is None:
                logger.info(
                    "Визуальный анализ не определил координаты для элемента '%s'.", elem_name
                )
                return f"Элемент '{elem_name}' не найден на экране через визуальный анализ."

            self.vision_agent.click_at(target_x, target_y, verify_change=False)
            return f"Элемент '{elem_name}' нажат через визуальный агент (Vision Fallback)."
        except PlannerUnavailableError:
            raise
        except Exception as exc:
            logger.warning("Ошибка при визуальном клике VisionAgent: %s", exc)
            return f"Элемент '{elem_name}' не найден на экране через визуальный анализ."

    def _has_stream_drawer(self) -> bool:
        """Проверяет, поддерживает ли ChatDrawer потоковое создание карточек."""
        drawer = getattr(self.spotlight_bar, "chat_drawer", None)
        if callable(drawer):
            drawer = drawer()
        return drawer is not None and hasattr(drawer, "add_message")

    def _setup_stream_card(self) -> Any | None:
        """Создает карточку ассистента в ChatDrawer для отображения живой печати."""
        drawer = getattr(self.spotlight_bar, "chat_drawer", None)
        if callable(drawer):
            drawer = drawer()

        if drawer is None or not hasattr(drawer, "add_message"):
            return None

        card = drawer.add_message("assistant", "", status="running")
        if hasattr(drawer, "is_expanded") and not drawer.is_expanded():
            if hasattr(drawer, "toggle"):
                drawer.toggle(expand=True)
        return card

    def _ui_begin_stream_card(self) -> None:
        """Слот главного потока Qt: открывает новую карточку для потокового вывода."""
        self._stream_ui_tokens = []
        self._active_stream_card = self._setup_stream_card()

    def _ui_begin_traced_stream(self, trace: TaskTrace) -> None:
        self._ui_begin_stream_card()
        from gui.chat_drawer import MessageCard

        card = self._active_stream_card
        if not isinstance(card, MessageCard):
            return
        if isinstance(self.spotlight_bar, SpotlightBar):
            self.spotlight_bar.chat_drawer.follow_latest_response()
        monitor = FirstVisibleResponse(card, lambda: trace.mark("first_visible_response"))
        first_content = True

        def watch_text() -> None:
            nonlocal first_content
            if card.get_text().strip():
                if first_content and isinstance(self.spotlight_bar, SpotlightBar):
                    self.spotlight_bar.chat_drawer.follow_latest_response()
                first_content = False
                target = card._stream_view.viewport() if card._stream_view else card._text_label
                monitor.watch(target)

        card.content_resized.connect(watch_text)

    def _ui_on_stream_chunk(self, chunk: str) -> None:
        """Слот главного потока Qt: дописывает входящий токен в активную карточку чата."""
        card = self._active_stream_card
        from gui.chat_drawer import MessageCard

        if isinstance(card, MessageCard):
            card.append_stream_text(chunk)
            return
        self._stream_ui_tokens.append(chunk)
        if card is not None and hasattr(card, "set_text"):
            card.set_text("".join(self._stream_ui_tokens))

    def _ui_finish_stream_card(self, status: str) -> None:
        """Слот главного потока Qt: завершает потоковую карточку с указанным статусом."""
        card = self._active_stream_card
        if card is not None and hasattr(card, "set_status"):
            card.set_status(status)
        self._active_stream_card = None
        self._stream_ui_tokens = []

    def _finish_stream_card_safe(self, status: str) -> None:
        """Потокобезопасно переводит активную стриминговую карточку в статус 'done' или 'error'."""
        if self._is_gui_thread():
            self._ui_finish_stream_card(status)
            return
        self.voice_bridge.stream_card_finished.emit(status)

    def _stream_cognitive_response(
        self, text: str, history: list[dict[str, str]] | None = None,
        *, attachment: Attachment | None = None, client: LocalLLMClient | None = None,
    ) -> str:
        """Потоковая генерация ответа через LLM с озвучиванием и неблокирующей живой печатью."""
        client = client or self.llm_client
        has_drawer = self._has_stream_drawer()
        if has_drawer:
            if self._task_trace and self._is_gui_thread():
                self._ui_begin_traced_stream(self._task_trace)
            elif self._task_trace:
                self.voice_bridge.traced_stream_started.emit(self._task_trace)
            elif self._is_gui_thread():
                self._ui_begin_stream_card()
            else:
                self.voice_bridge.stream_card_started.emit()

        card_finished = False
        accumulator = SentenceAccumulator()
        sentence_queue: queue.Queue[str | None] = queue.Queue()

        def _queue_iter() -> Iterator[str]:
            while not self.failsafe_monitor.is_interrupted():
                item = sentence_queue.get()
                if item is None or self.failsafe_monitor.is_interrupted():
                    break
                yield item

        synthesizer = (
            getattr(self.voice_pipeline, "synthesizer", None) if self.enable_voice else None
        )
        can_speak = (
            self.enable_voice
            and not self.tray_manager.is_muted()
            and synthesizer is not None
            and hasattr(synthesizer, "speak_stream")
        )
        if can_speak and synthesizer is not None:
            trace = self._task_trace
            if (
                trace
                and "on_playback_started" in inspect.signature(synthesizer.speak_stream).parameters
            ):
                synthesizer.speak_stream(
                    _queue_iter(), on_playback_started=lambda: trace.mark("first_audio")
                )
            else:
                synthesizer.speak_stream(_queue_iter())
            self._audio_streamed = True

        audio_queued = False
        tokens: list[str] = []
        try:
            raw_ctx = (
                ""
                if attachment is not None or self._model_source == "openrouter"
                else self.memory_manager.format_system_prompt_context()
            )
            memory_ctx = raw_ctx if isinstance(raw_ctx, str) else ""
            stream_kwargs: dict[str, Any] = {}
            if attachment is not None:
                stream_kwargs["attachment"] = attachment
            if history and self._accepts_kwarg(client.generate_response_stream, "history"):
                stream_kwargs["history"] = history
            if memory_ctx:
                sys_prompt = f"{DEFAULT_CHAT_SYSTEM_PROMPT}\n\n{memory_ctx}"
                if self._accepts_kwarg(client.generate_response_stream, "system_prompt"):
                    stream_kwargs["system_prompt"] = sys_prompt
            if (
                "cancelled"
                in inspect.signature(client.generate_response_stream).parameters
            ):
                stream_kwargs["cancelled"] = self.failsafe_monitor.is_interrupted
            stream_gen = client.generate_response_stream(text, **stream_kwargs)

            for chunk in stream_gen:
                if self.failsafe_monitor.is_interrupted():
                    if synthesizer is not None and hasattr(synthesizer, "stop"):
                        synthesizer.stop()
                    if has_drawer:
                        self._finish_stream_card_safe("error")
                        card_finished = True
                    raise InterruptedError("Операция экстренно прервана пользователем (FailSafe).")

                if not tokens and self._task_trace:
                    self._task_trace.mark("first_text")
                tokens.append(chunk)
                try:
                    self.voice_bridge.stream_chunk_received.emit(chunk)
                except Exception as exc:
                    logger.debug("Ошибка отправки stream_chunk_received: %s", exc)

                for sentence in accumulator.feed(chunk):
                    if can_speak:
                        if not audio_queued and self._task_trace:
                            self._task_trace.mark("first_sentence")
                        audio_queued = True
                        sentence_queue.put(sentence)

            tail = accumulator.flush()
            if tail and can_speak:
                if not audio_queued and self._task_trace:
                    self._task_trace.mark("first_sentence")
                sentence_queue.put(tail)

            full_text = "".join(tokens).strip()
            if not full_text and attachment is not None:
                return "Не удалось получить ответ модели по вложению."
            if not full_text and self._model_source == "openrouter":
                return self._external_model_unavailable()
            if not full_text:
                fb_engine = getattr(client, "fallback_engine", None)
                if fb_engine is not None and hasattr(fb_engine, "respond"):
                    fb_reply = fb_engine.respond(text)
                    if isinstance(fb_reply, str) and fb_reply.strip():
                        full_text = fb_reply.strip()
                if not full_text:
                    full_text = "Нет ответа от локальной модели."
            if has_drawer:
                self._finish_stream_card_safe("done")
                card_finished = True
                self._current_response_streamed = True

            return full_text
        finally:
            if can_speak:
                sentence_queue.put(None)
            if has_drawer and not card_finished:
                self._finish_stream_card_safe("error")

    def _handle_ai_cognitive(self, text: str) -> str:
        """Обработка свободного запроса через локальную модель LLM (планирование/ответ)."""
        if self.llm_client.is_healthy():
            memory_ctx = (
                ""
                if self._model_source == "openrouter"
                else self.memory_manager.format_system_prompt_context()
            )
            if memory_ctx:
                base_planner = (
                    "Ты голосовой ассистент и планировщик действий ОС Windows. "
                    "Всегда выбирай подходящий инструмент (function calling), когда пользователь "
                    "просит выполнить действие на компьютере или в интернете. "
                    "Если пользователь просит включить, найти или открыть видео/музыку на YouTube "
                    "(включая 'открой прикольное видео на ютуб на свой вкус'), обязательно вызывай "
                    "search_web с engine='youtube' и конкретным интересным поисковым запросом."
                )
                planner_sys = f"{base_planner}\n\n{memory_ctx}"
                actions = self.llm_client.plan_actions(text, system_prompt=planner_sys)
            else:
                actions = self.llm_client.plan_actions(text)
            if actions:
                return self._execute_planned_actions(actions, goal=text)
            return self._stream_cognitive_response(text)

        if self._model_source not in {"bundled", "hybrid_bundled"}:
            return self._external_model_unavailable()
        lower = text.strip().lower()
        if any(w in lower for w in ("привет", "здравствуй", "добрый день")):
            return self._stream_cognitive_response(text)

        self.os_controller.search(text)
        return f"Команда не найдена локально. Выполняю поиск в сети: {text}"

    def _execute_planned_actions(self, actions: list[dict[str, Any]], *, goal: str = "") -> str:
        """Исполнение последовательности действий, сгенерированных LLM/VLM."""
        results: list[str] = []
        for action in actions:
            tool_name = str(action.get("tool", ""))
            parameters = action.get("parameters", {})
            if isinstance(parameters, dict):
                self.failsafe_monitor.check_abort()
                if unbound_effect("run_command", {"command": goal}, ""):
                    if tool_name in {"click_screen", "click_som", "press_key", "type_text"}:
                        return "Действие остановлено. Укажите точное имя элемента и окно."
                    if tool_name == "click_ui_element":
                        element = str(parameters.get("element_name", ""))
                        window = str(parameters.get("window_title", "")) or None
                        return self._click_ui_with_consent(element, window)
                res = self._execute_planned_tool(tool_name, parameters)
                results.append(res)
                if (
                    tool_name == "delete_user_note"
                    or (tool_name == "window_control" and parameters.get("action") == "close")
                    or unbound_effect(tool_name, parameters, "")
                ):
                    break
        return " ".join(results) if results else "Действия не запланированы."

    def _click_ui_with_consent(self, element: str, window_title: str | None) -> str:
        if self.uia_manager.click_with_consent(element, window_title, self._consent_dialog.confirm):
            return f"Нажат элемент {element}."
        return "Нажатие остановлено. Требуется подтверждение актуального элемента."

    def _execute_single_action(self, tool: str, params: dict[str, Any]) -> str:
        """Алиас для обратной совместимости с существующими тестами."""
        return self._execute_planned_tool(tool, params)

    def _execute_planned_tool(self, tool: str, params: dict[str, Any]) -> str:
        """Исполнение одного действия из списка системных инструментов."""
        if tool == "open_application":
            app_name = str(params.get("app_name", ""))
            apps = self.app_finder.find(app_name)
            if apps and self._launch_app(apps[0].path):
                return f"Запущено приложение: {apps[0].name}."
            return f"Приложение '{app_name}' не найдено."

        if tool == "open_url":
            url = str(params.get("url", ""))
            self.os_controller.open_url(url)
            return f"Открыт веб-сайт: {url}."

        if tool == "search_web":
            query = str(params.get("query", ""))
            engine = str(params.get("engine", "google"))
            if engine == "google":
                self.os_controller.search(query)
            else:
                self.os_controller.search(query, engine=engine)
            return f"Выполнен поиск в сети: {query}."

        if tool == "run_command":
            cmd = str(params.get("command", ""))
            self._check_shell_command(cmd)
            code, stdout, stderr = self.os_controller.run_command(cmd)
            return f"Команда '{cmd}' выполнена." if code == 0 else f"Ошибка команды: {stderr}."

        if tool == "window_control":
            action = str(params.get("action", ""))
            target = str(params.get("target_window", ""))
            return self._execute_window_action(action, target)

        if tool == "click_screen":
            x = int(params.get("x", 0))
            y = int(params.get("y", 0))
            btn = str(params.get("button", "left"))
            self.vision_agent.click_at(x, y, button=btn)
            return f"Клик по координатам ({x}, {y})."

        if tool == "type_text":
            txt = str(params.get("text", ""))
            self.vision_agent.type_text(txt)
            if params.get("press_enter"):
                self.vision_agent.press_key("enter")
            return f"Введен текст: '{txt}'."

        if tool == "inspect_screen":
            info = self.vision_agent.inspect_screen()
            return f"Снимок экрана: {info['width']}x{info['height']}."

        if tool == "click_ui_element":
            elem_name = str(params.get("element_name", ""))
            win_title = str(params.get("window_title", "")) or None
            ctrl_type = str(params.get("control_type", "")) or None
            if unbound_effect(tool, params, ""):
                return self._click_ui_with_consent(elem_name, win_title)
            if self.uia_manager.click_element(
                elem_name, window_title=win_title, control_type=ctrl_type
            ):
                target_str = f"'{elem_name}'" + (f" в окне '{win_title}'" if win_title else "")
                return f"Нажат элемент UI Automation {target_str}."

            logger.info(
                "Элемент '%s' не найден в UIA. Каскадный переход на VisionAgent.",
                elem_name,
            )
            return self._fallback_click_with_vision(elem_name, "")

        if tool == "type_into_ui_element":
            elem_name = str(params.get("element_name", ""))
            text_val = str(params.get("text", ""))
            win_title = str(params.get("window_title", "")) or None
            if self.uia_manager.type_into_element(elem_name, text_val, window_title=win_title):
                target_str = f"'{elem_name}'" + (f" в окне '{win_title}'" if win_title else "")
                return f"Введен текст '{text_val}' в элемент {target_str}."

            self.vision_agent.type_text(text_val)
            return f"Введен текст '{text_val}' через клавиатурный ввод."

        if tool == "inspect_ui_elements":
            win_title = str(params.get("window_title", "")) or None
            elements = self.uia_manager.inspect_window_elements(window_title=win_title)
            count = len(elements)
            target = f"в окне '{win_title}'" if win_title else "в активном окне"
            return f"Найдено {count} элементов UI Automation {target}."

        if tool == "store_user_fact":
            key = str(params.get("key", "")).strip()
            val = str(params.get("value", "")).strip()
            cat = str(params.get("category", "general")).strip()
            if not key or not val:
                return "Ошибка: пустой ключ или значение факта."
            self.memory_manager.set_fact(key, val, category=cat)
            return f"Факт '{key}' сохранен в память."

        if tool == "retrieve_user_facts":
            cat_query: str | None = str(params.get("category", "")).strip() or None
            facts = self.memory_manager.list_facts(category=cat_query)
            if not facts:
                return "Факты не найдены."
            return "Сохраненные факты: " + ", ".join(f"{k}: {v}" for k, v in facts.items()) + "."

        if tool == "add_user_note":
            content = str(params.get("content", "")).strip()
            if not content:
                return "Ошибка: пустой текст заметки."
            nid = self.memory_manager.add_note(content)
            return f"Заметка #{nid} добавлена."

        if tool == "list_user_notes":
            notes_query: str | None = str(params.get("query", "")).strip() or None
            notes = self.memory_manager.list_notes(only_active=True, query=notes_query)
            if not notes:
                return "Заметки не найдены."
            return "Заметки: " + "; ".join(f"#{n['id']} {n['content']}" for n in notes) + "."

        if tool == "delete_user_note":
            nid = int(params.get("note_id", 0))
            return self._delete_note_with_consent(nid)

        return f"Инструмент '{tool}' не поддерживается."

    def _execute_window_action(self, action: str, target: str) -> str:
        """Исполнение действия с окном или системной громкостью."""
        if action == "volume_up":
            self.os_controller.volume_up()
            return "Громкость увеличена."
        if action == "volume_down":
            self.os_controller.volume_down()
            return "Громкость уменьшена."
        if action == "mute":
            self.os_controller.volume_mute()
            return "Звук переключен."
        if action == "minimize":
            self.os_controller.minimize_window(target)
            return "Окно свернуто."
        if action == "maximize":
            self.os_controller.maximize_window(target)
            return "Окно развернуто."
        if action == "close":
            return self._close_window_with_consent(target)
        if action == "restore":
            self.os_controller.focus_window(target)
            return "Окно восстановлено."
        if action == "minimize_all":
            self.os_controller.minimize_window("")
            self.os_controller.minimize_all()
            return "Все окна свернуты."
        return f"Действие с окном '{action}' выполнено."

    def _launch_app(self, app_path: str) -> bool:
        """
        Безопасный запуск исполняемого файла приложения.

        Args:
            app_path: Путь к файлу программы.

        Returns:
            bool: True при успешном запуске.
        """
        try:
            if hasattr(os, "startfile"):
                os.startfile(app_path)
                return True

            subprocess.Popen([app_path], shell=True)  # noqa: S602
            return True
        except Exception as exc:
            logger.error("Не удалось запустить приложение '%s': %s", app_path, exc)
            return False

    def _on_spotlight_mute_toggled(self, muted: bool) -> None:
        """Синхронизирует нажатие кнопки микрофона в SpotlightBar с системным треем."""
        if self.tray_manager.is_muted() != muted:
            self.tray_manager.set_muted(muted)
            return
        self.handle_mute_toggled(muted)

    def handle_mute_toggled(self, muted: bool) -> None:
        """
        Обработка отключения или включения микрофона.

        Args:
            muted: True, если микрофон отключен.
        """
        logger.info("Состояние микрофона изменено: muted=%s", muted)
        if hasattr(self.spotlight_bar, "set_muted"):
            try:
                self.spotlight_bar.set_muted(muted)
            except Exception as exc:
                logger.debug("Ошибка синхронизации состояния микрофона в SpotlightBar: %s", exc)
        try:
            if hasattr(self.voice_pipeline, "set_muted"):
                self.voice_pipeline.set_muted(muted)
        except Exception as exc:
            logger.warning("Ошибка установки режима mute в VoicePipeline: %s", exc)

        if muted:
            try:
                synth = getattr(self.voice_pipeline, "synthesizer", None)
                if synth is not None and hasattr(synth, "stop"):
                    synth.stop()
            except Exception as exc:
                logger.debug("Ошибка при остановке синтезатора: %s", exc)

    def _release_dependency_locks(self) -> None:
        """Останавливает llama-server и освобождает файловые блокировки голосовых моделей."""
        try:
            self.llama_manager.stop()
        except Exception as exc:
            logger.debug("Ошибка остановки llama_manager перед удалением: %s", exc)

        is_running_fn = getattr(self.voice_pipeline, "is_running", None)
        was_running = bool(is_running_fn()) if callable(is_running_fn) else False
        self._voice_was_running_before_delete = was_running
        if was_running:
            try:
                self.voice_pipeline.stop()
            except Exception as exc:
                logger.debug("Ошибка остановки voice_pipeline перед удалением: %s", exc)

        release_fn = getattr(self.voice_pipeline, "release_models", None)
        if callable(release_fn):
            try:
                release_fn()
            except Exception as exc:
                logger.debug("Ошибка release_models перед удалением: %s", exc)

    def _on_dependencies_changed(self) -> None:
        """Перезагружает голосовые движки, чипы и при наличии VAD перезапускает голос."""
        reload_fn = getattr(self.voice_pipeline, "reload_engines_from_settings", None)
        if callable(reload_fn):
            try:
                reload_fn()
            except Exception as exc:
                logger.debug("Ошибка перезагрузки движков после изменения зависимостей: %s", exc)

        was_running = self._voice_was_running_before_delete
        self._voice_was_running_before_delete = False

        if was_running and self.enable_voice:
            from core.bootstrap import DependencyManager

            report = DependencyManager().inspect()
            vad_installed = any(it.id == "silero_vad" and it.installed for it in report.items)
            if vad_installed:
                try:
                    self.voice_pipeline.start()
                except Exception as exc:
                    logger.warning("Не удалось перезапустить голосовой конвейер: %s", exc)

        self._refresh_context_chips()

    def open_dependency_manager(self) -> None:
        """Открывает диалог управления локальными моделями и зависимостями."""
        from gui.setup_dialog import DependencySetupDialog

        dialog = DependencySetupDialog(
            manage_mode=True,
            on_before_delete=self._release_dependency_locks,
            on_after_delete=self._on_dependencies_changed,
        )
        dialog.exec()

    def open_memory_dialog(self) -> None:
        """Открывает память между командами, чтобы сброс не пересекался с записью истории."""
        from gui.memory_dialog import MemoryDialog

        with self._execution_lock:
            if self._memory_dialog_open or self._scenario_dialog_open:
                return
            worker = self._command_worker
            busy = self._is_executing_command or (worker is not None and worker.isRunning())
            if not busy:
                self._memory_dialog_open = True
        if busy:
            self.spotlight_bar.show_quick_result("Дождитесь завершения команды и откройте память.")
            return
        try:
            MemoryDialog(
                self.memory_manager,
                on_changed=self._refresh_context_chips,
                on_reset=self._clear_memory_view,
            ).exec()
        finally:
            with self._execution_lock:
                self._memory_dialog_open = False

    def _clear_memory_view(self) -> None:
        """Удаляет копии истории и последней команды из текущего сеанса."""
        self._last_agent_goal = ""
        self._task_goal = ""
        self._scenario_candidate = None
        self._pending_apps.clear()
        self._agent_step_cards.clear()
        self.spotlight_bar.chat_drawer.clear()
        self.spotlight_bar.clear_input()
        self.spotlight_bar.show_quick_result("")
        self._refresh_context_chips()

    def open_scenarios_dialog(self) -> None:
        """Открывает сохранённые сценарии между задачами."""
        from gui.scenario_dialog import ScenarioDialog

        with self._execution_lock:
            if self._memory_dialog_open or self._scenario_dialog_open:
                return
            worker = self._command_worker
            busy = self._is_executing_command or (worker is not None and worker.isRunning())
            if not busy:
                self._scenario_dialog_open = True
        if busy:
            self.spotlight_bar.show_quick_result(
                "Дождитесь завершения команды и откройте сценарии."
            )
            return
        try:
            store = ScenarioStore(get_database_path("scenarios.db"))
            dialog = ScenarioDialog(store, self._scenario_candidate)
            dialog.exec()
        except (OSError, sqlite3.Error, ValueError):
            QMessageBox.warning(None, "Сценарии", "Не удалось открыть хранилище сценариев.")
            return
        finally:
            with self._execution_lock:
                self._scenario_dialog_open = False
        if dialog.selected_scenario is not None:
            scenario = dialog.selected_scenario
            self.execute_command_async(scenario.goal, scenario=scenario)

    def open_settings_dialog(self) -> None:
        """Открывает окно системных настроек GupkaCommander."""
        from gui.settings_dialog import SettingsDialog

        prev_tts = str(getattr(self.voice_pipeline, "_tts_engine", "")).strip().lower()
        dialog = SettingsDialog(
            on_open_models=self.open_dependency_manager, on_open_memory=self.open_memory_dialog
        )
        dialog.exec()
        self._apply_ui_settings()

        reload_fn = getattr(self.voice_pipeline, "reload_engines_from_settings", None)
        if callable(reload_fn):
            try:
                reload_fn()
            except Exception as exc:
                logger.warning("Ошибка перезагрузки голосовых движков: %s", exc)

        new_tts = str(getattr(self.voice_pipeline, "_tts_engine", "")).strip().lower()
        if (
            self.enable_llm_autostart
            and new_tts in {"qwen3-tts", "qwen-tts", "qwen_tts"}
            and new_tts != prev_tts
        ):
            tts_starter = getattr(self.llama_manager, "start_tts", None)
            if callable(tts_starter):
                threading.Thread(
                    target=tts_starter,
                    name="LlamaTTSAutostart",
                    daemon=True,
                ).start()
        if new_tts == "piper" and new_tts != prev_tts:
            self._prepare_voice()

        self._sync_voice_hotkey()
        self._refresh_context_chips()

    def _prepare_voice(self) -> None:
        if type(self.voice_pipeline) is VoicePipeline:
            threading.Thread(target=self.voice_pipeline.prepare_tts, daemon=True).start()

    def _arm_voice_capture(self) -> None:
        if isinstance(self.voice_pipeline, VoicePipeline):
            self.voice_pipeline.arm_voice_capture()

    def _sync_voice_hotkey(self) -> None:
        if (
            self.enable_hotkey
            and self.enable_voice
            and isinstance(self.voice_pipeline, VoicePipeline)
            and getattr(self.voice_pipeline, "push_to_talk", False) is True
        ):
            self._voice_hotkey.start()
        elif self._voice_hotkey.is_active:
            self._voice_hotkey.stop()

    def _start_llama_servers(self) -> None:
        """Запускает VLM (:8080) и Qwen3-TTS (:8081) под контролем VRAMBudgetGuard."""
        if self._model_source not in {"bundled", "hybrid_bundled"}:
            if self.enable_voice:
                threading.Thread(target=self.llama_manager.start_tts, daemon=True).start()
            return
        if self.model_lifecycle:
            self.model_lifecycle.preload()
            return
        starter = getattr(self.llama_manager, "start_all", None) or self.llama_manager.start
        threading.Thread(target=starter, name="LlamaServerAutostart", daemon=True).start()

    def start(self, start_hidden: bool = False) -> None:
        """
        Запуск всех подсистем приложения.

        Args:
            start_hidden: Если True, окно SpotlightBar не отображается при старте
                          (тихий запуск в системный трей).
        """
        logger.info("Запуск подсистем GupkaCommander (start_hidden=%s)...", start_hidden)

        # Spotlight — служебное окно Qt. Закрытие диалога файла не должно завершать агент.
        self._app.setQuitOnLastWindowClosed(False)

        # 0. Монитор безопасности FailSafe
        try:
            self.failsafe_monitor.start()
        except Exception as exc:
            logger.warning("Не удалось запустить FailSafeMonitor: %s", exc)

        # 0.5. Автозапуск локального llama-server.exe в фоне (если скачан VLM)
        if self.enable_llm_autostart:
            self._start_llama_servers()

        # 1. Системный трей
        if self.enable_tray:
            self.tray_manager.show()

        # 2. Глобальные горячие клавиши (Alt+Space)
        if self.enable_hotkey:
            self.hotkey_manager.start()
            self._sync_voice_hotkey()

        # 3. Голосовой конвейер
        if self.enable_voice:
            try:
                self.voice_pipeline.start()
                self._prepare_voice()
                self._abort_timer.start()
            except Exception as exc:
                logger.warning("Не удалось запустить голосовой конвейер: %s", exc)

        self._prepare_startup_resume()

        # 4. Отображение главного окна SpotlightBar и обновление контекстных чипов
        if not start_hidden:
            self.spotlight_bar.show_bar()
        self._refresh_context_chips()
        logger.info("GupkaCommander успешно запущен и готов к работе.")

    def shutdown(self) -> None:
        """Корректное завершение работы и освобождение системных ресурсов."""
        if self._is_shutting_down:
            return
        self._is_shutting_down = True
        self._abort_timer.stop()
        logger.info("Остановка GupkaCommander...")

        # 0. Остановка активного фонового воркера команд
        worker = self._command_worker
        if worker is not None and worker.isRunning():
            try:
                self.failsafe_monitor.trigger_abort("Application shutdown")
            except Exception:
                pass
            worker.wait(1500)
        self._command_worker = None

        if self.model_lifecycle:
            self.model_lifecycle.close()
        # 0.5. Остановка монитора безопасности FailSafe
        try:
            self.failsafe_monitor.stop()
        except Exception as exc:
            logger.debug("Ошибка при остановке FailSafeMonitor: %s", exc)

        # 1. Остановка управляемого процесса llama-server.exe
        try:
            self.llama_manager.stop()
        except Exception as exc:
            logger.debug("Ошибка при остановке LlamaServerManager: %s", exc)

        if self.enable_hotkey:
            try:
                self._voice_hotkey.stop()
                self.hotkey_manager.stop()
            except Exception as exc:
                logger.debug("Ошибка при остановке HotkeyManager: %s", exc)

        if self.enable_voice:
            try:
                self.voice_pipeline.stop()
            except Exception as exc:
                logger.debug("Ошибка при остановке VoicePipeline: %s", exc)

        try:
            self.spotlight_bar.hide_bar()
            self.tray_manager.hide()
        except Exception as exc:
            logger.debug("Ошибка при скрытии интерфейса: %s", exc)

        try:
            self.memory_manager.close()
        except Exception as exc:
            logger.debug("Ошибка при закрытии базы данных памяти: %s", exc)

        logger.info("GupkaCommander остановлен.")


def parse_arguments() -> argparse.Namespace:
    """Парсинг аргументов командной строки."""
    parser = argparse.ArgumentParser(description="GupkaCommander Desktop Voice & Fast-Path Agent")
    parser.add_argument(
        "--no-voice",
        action="store_true",
        help="Отключить голосовой конвейер (AudioCapture, Whisper STT, Piper TTS)",
    )
    parser.add_argument(
        "--no-hotkey",
        action="store_true",
        help="Отключить глобальный перехват Alt+Space",
    )
    parser.add_argument(
        "--no-tray",
        action="store_true",
        help="Отключить иконку в системном трее",
    )
    parser.add_argument(
        "--headless",
        action="store_true",
        help="Запустить интерфейс в headless режиме (offscreen)",
    )
    parser.add_argument(
        "--quiet",
        "-q",
        action="store_true",
        help="Запустить приложение свернутым в системный трей без показа SpotlightBar",
    )
    parser.add_argument(
        "--setup",
        action="store_true",
        help="Принудительно открыть окно проверки и загрузки локальных моделей при старте",
    )
    parser.add_argument(
        "--skip-setup",
        action="store_true",
        help="Пропустить автоматическую проверку и диалог загрузки моделей при старте",
    )
    parser.add_argument(
        "--remove-dependencies",
        action="store_true",
        help="Удалить все скачанные модели и llama-server.exe без запуска GUI",
    )
    parser.add_argument(
        "--yes",
        "-y",
        action="store_true",
        help="Подтвердить CLI-операцию удаления зависимостей без запроса ввода",
    )
    parser.add_argument(
        "--benchmark-ui", type=Path, metavar="JSON", help="Замер Alt+Space на рабочем столе"
    )
    parser.add_argument(
        "--benchmark-chat", type=Path, metavar="JSON", help="Замер первого текста в интерфейсе"
    )
    parser.add_argument(
        "--benchmark-windows", type=Path, metavar="JSON", help="Приёмочные сценарии UI Automation"
    )
    parser.add_argument(
        "--benchmark-voice", type=Path, metavar="JSON", help="Приёмка команд через микрофон"
    )
    parser.add_argument(
        "--benchmark-voice-english",
        action="store_true",
        help="Использовать английские фразы при приёмке микрофона",
    )
    parser.add_argument(
        "--benchmark-voice-wake", action="store_true", help="Приёмка активации ключевой фразой"
    )
    parser.add_argument(
        "--benchmark-voice-auto", action="store_true", help="Приёмка автоопределения языка речи"
    )
    parser.add_argument(
        "--diagnostics", type=Path, metavar="JSON", help="Записать диагностику сборки и профиля"
    )
    return parser.parse_args()


def _handle_cli_remove_dependencies(assume_yes: bool) -> int:
    """Выполняет безопасное удаление моделей и бинарников через CLI без GUI."""
    from core.bootstrap import DependencyManager, format_size_ru

    manager = DependencyManager()
    total_mb = manager.get_installed_size_mb()
    if not assume_yes:
        prompt = (
            f"Удалить все скачанные модели и llama-server.exe (~{format_size_ru(total_mb)}) "
            f"в {manager.models_dir} и {manager.bin_dir}? [y/N]: "
        )
        try:
            answer = input(prompt).strip().lower()
        except EOFError:
            answer = ""
        if answer not in {"y", "yes", "д", "да"}:
            print("Удаление зависимостей отменено.")
            return 0

    result = manager.delete_all_dependencies()
    freed_str = format_size_ru(result.freed_mb)
    if result.ok:
        print(f"Готово: удалено файлов — {result.deleted_files}, освобождено {freed_str}.")
        return 0

    errors = "; ".join(f"{k}: {v}" for k, v in result.failed.items())
    print(
        f"Удаление завершено с ошибками: удалено файлов — {result.deleted_files}, "
        f"освобождено {freed_str}. Ошибки: {errors}"
    )
    return 1


def main() -> int:
    """Точка входа запуска приложения GupkaCommander."""
    # 0. Инициализация Per-Monitor DPI Awareness и файлового логирования
    from core.vision.screen_capture import set_dpi_awareness

    set_dpi_awareness()
    log_path = setup_logging()
    logger.info("Запуск GupkaCommander. Лог-файл: %s", log_path)

    args = parse_arguments()

    if args.remove_dependencies:
        return _handle_cli_remove_dependencies(assume_yes=bool(args.yes))

    if args.headless or os.environ.get("QT_QPA_PLATFORM") == "offscreen":
        os.environ["QT_QPA_PLATFORM"] = "offscreen"

    app = QApplication.instance()
    if not isinstance(app, QApplication):
        app = QApplication(sys.argv)

    if args.benchmark_ui:
        from scripts.benchmark_ui import run_ui_benchmark

        return run_ui_benchmark(app, args.benchmark_ui)
    if args.benchmark_chat:
        from scripts.benchmark_chat import run_chat_benchmark

        return run_chat_benchmark(app, args.benchmark_chat, GupkaCommanderApp)
    if args.benchmark_windows:
        from scripts.benchmark_windows import run_windows_benchmark

        return run_windows_benchmark(app, args.benchmark_windows, GupkaCommanderApp)
    if args.benchmark_voice:
        from scripts.benchmark_voice import run_voice_benchmark

        return run_voice_benchmark(
            app,
            args.benchmark_voice,
            GupkaCommanderApp,
            english=args.benchmark_voice_english,
            wake_phrase=args.benchmark_voice_wake,
            auto_language=args.benchmark_voice_auto,
        )
    if args.diagnostics:
        from core.diagnostics import capture_diagnostics

        args.diagnostics.write_text(
            json.dumps(capture_diagnostics(), ensure_ascii=False, indent=2), encoding="utf-8"
        )
        return 0

    icon_path = get_icon_path()
    if icon_path.exists():
        app.setWindowIcon(QIcon(str(icon_path)))

    # Проверка и загрузка недостающих моделей с разрешения пользователя до инициализации ядра
    from gui.setup_dialog import run_startup_dependency_check

    run_startup_dependency_check(
        force_setup=bool(args.setup),
        skip_setup=bool(args.skip_setup),
        headless=bool(args.headless),
        quiet=bool(args.quiet),
        enable_voice=not args.no_voice,
    )

    if not (args.headless or args.quiet or args.no_voice):
        from gui.settings_dialog import offer_piper_voice_upgrade

        offer_piper_voice_upgrade()

    commander = GupkaCommanderApp(
        app=app,
        enable_voice=not args.no_voice,
        enable_hotkey=not args.no_hotkey,
        enable_tray=not args.no_tray,
        enable_llm_autostart=not args.headless,
        async_execution=not args.headless,
        checkpoint_store=CheckpointStore(get_database_path("task_checkpoints.db")),
    )

    commander.start(start_hidden=bool(args.quiet))

    # В headless режиме не блокируем процесс бесконечно
    if args.headless:
        commander.shutdown()
        return 0

    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
