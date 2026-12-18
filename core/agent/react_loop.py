"""Автономный цикл рассуждения и действий ReActEngine для GupkaCommander 2.0.

Реализует цикл Observe -> Think -> Act -> Verify:
- Observe: активный MonitorInfo, Browser CDP DOM или Microsoft UIA, эскалация на SoM Vision.
- Think: LocalLLMClient с контекстом MemoryManager (факты, заметки, прошлые эпизоды).
- Act: ToolRegistry с эскалацией Fast-Path -> UIA/CDP -> SoM Vision и батчами UFO2.
- Verify: StepVerifier (dhash/UIA/DOM diff, anti-loop guard, Esc FailSafe).
"""

from __future__ import annotations

import dataclasses
import inspect
import logging
import re
import sqlite3
import time
from collections.abc import Callable
from typing import Any, Literal

import win32gui  # type: ignore[import-untyped]

from core.agent.checkpoint_store import CheckpointStore
from core.agent.goal_verification import (
    GoalEvidence,
    driver_status,
    find_app_window,
    find_observation_evidence,
    is_driver_check,
)
from core.agent.step_verifier import StateSnapshot, StepVerifier
from core.agent.task_pause import TaskPause
from core.agent.tool_registry import EngineType, ToolExecutionResult, ToolRegistry
from core.brain.llm_client import (
    LocalLLMClient,
    PlannerUnavailableError,
    RejectedPlanError,
    strip_thinking_tags,
)
from core.browser.cdp_bridge import BrowserCDPBridge
from core.consent import consent_deadline, unbound_effect
from core.failsafe import FailSafeMonitor, get_failsafe_monitor
from core.memory.memory_manager import MemoryManager
from core.routing.intent_router import IntentRouter
from core.uia.uia_controller import INTERACTIVE_CONTROL_TYPE_IDS, UIAutomationManager
from core.vision.monitor_manager import MonitorInfo, MonitorManager
from core.vision.screen_capture import ScreenCapture, norm_to_screen
from core.vision.som_annotator import SoMAnnotator
from core.vision.vision_agent import visual_target_matches_window
from core.vision.windows_ocr import read_ocr_landmarks

logger = logging.getLogger(__name__)

StepStatus = Literal["running", "done", "error"]
TaskStatus = Literal["succeeded", "blocked", "needs_input", "cancelled", "failed"]
TimingCallback = Callable[[str, float], None]

_DEFAULT_MAX_STEPS = 12
_DEFAULT_BUDGET_SECONDS = 90.0
_DEFAULT_MAX_BATCH = 3
_NVIDIA_APP = "NVIDIA App.exe"
_DRIVER_TAB_NAMES = {
    "drivers",
    "drivers, has notification",
    "драйверы",
    "драйверы, has notification",
}
_READ_ONLY_TOOLS = frozenset({"browser_inspect", "inspect_ui_elements", "wait_seconds"})
_CLICK_TOOLS = frozenset({"click_ui_element", "click_screen", "click_som", "browser_click"})
_ORDERED_BUTTON_READOUT = re.compile(
    r"^последовательно\s+нажми\s+кнопки\s+([^.!?;]+)[.;]\s*"
    r"(?:прочитай|сообщи|скажи|покажи)\b",
    re.IGNORECASE,
)


class _UnverifiedCheckpointError(Exception):
    pass


class _CheckpointResumeError(Exception):
    pass


_BASE_REACT_SYSTEM_PROMPT = (
    "Ты автономный оператор Windows 11 GupkaCommander (режим ReAct). "
    "На каждом шаге выбирай 1–3 последовательных инструмента через function calling. "
    "Приоритет каналов: 1) Fast-Path (open_application, open_url, search_web, run_command), "
    "2) Browser CDP (browser_inspect, browser_click, browser_type, browser_navigate), "
    "3) Windows UIA (inspect_ui_elements, click_ui_element, type_into_ui_element), "
    "4) SoM Vision (click_som, click_screen, type_text, press_key). "
    "Правила: приложения открывай строго через open_application (не через голый run_command). "
    "Если UIA видит <= 6 кнопок окна (Electron/IDE: Antigravity, VS Code, браузер), "
    "используй Vision click_screen(x, y) (координаты 0..1000 по скриншоту), горячие клавиши "
    "press_key (например ctrl+n, ctrl+shift+p, ctrl+k) или run_command "
    "(создание папок/файлов и их открытие). "
    "Для нарисованной кнопки, которой нет в списке UIA или SoM, используй click_screen "
    "по центру кнопки на кадре. Индекс в квадратных скобках не является именем элемента UIA. "
    "Никогда не нажимай кнопки рамки окна Свернуть/Закрыть, если пользователь не просил. "
    "При замене выделенного текста введи только запрошенный текст. "
    "Если ввод уже подтверждён чтением поля, используй это наблюдение для итога. "
    "Когда цель достигнута, вызови finish_task с итогом на русском языке и evidence: "
    "дословная строка из актуального наблюдения, которая подтверждает цель. "
    "Если на странице уже появился ожидаемый результат, сразу вызови finish_task "
    "с success=true, summary и evidence. Чтение результата использует готовое наблюдение, "
    "поэтому не вызывай browser_inspect повторно без необходимости. "
    "Завершай задачу после отдельного наблюдения, а не в одном пакете с действием. "
    "Если без уточнения нельзя продолжить, укажи needs_input и сформулируй вопрос."
)

_WINDOW_CHROME_LABELS: frozenset[str] = frozenset(
    {
        "свернуть",
        "развернуть",
        "восстановить",
        "закрыть",
        "minimize",
        "maximize",
        "restore",
        "close",
    }
)
_WINDOW_CHROME_GOAL_RE = re.compile(
    r"\b(?:сверн\w*|разверн\w*|восстанов\w*|закр\w*|minimize|maximize|restore|close)\b",
    re.IGNORECASE,
)


@dataclasses.dataclass(frozen=True)
class AgentStepEvent:
    """Событие прогресса выполнения шага для карточек StepCard / AgentMiniBar."""

    step_index: int
    max_steps: int
    engine: EngineType
    title: str
    status: StepStatus
    duration_ms: float = 0.0
    detail: str = ""


@dataclasses.dataclass(frozen=True)
class ReActRunResult:
    """Подробный итог автономного прогона ReActEngine."""

    summary: str
    success: bool
    steps: list[dict[str, Any]]
    steps_executed: int
    aborted: bool = False
    duration_ms: float = 0.0
    status: TaskStatus = "failed"
    evidence: GoalEvidence | None = None
    checkpoint_id: str | None = None


@dataclasses.dataclass(frozen=True)
class _Outcome:
    status: TaskStatus
    summary: str
    evidence: GoalEvidence | None = None


@dataclasses.dataclass
class _RunContext:
    deadline: float
    max_steps: int
    on_timing: TimingCallback | None = None
    steps: list[dict[str, Any]] = dataclasses.field(default_factory=list)
    app_context: str = ""
    escalated: bool = False
    hint: str = ""
    extended: bool = False
    last_failed_target: tuple[str, dict[str, Any]] | None = None
    last_failed_scene: tuple[GoalEvidence, ...] = ()
    checkpoint_id: str | None = None
    resumed_steps: int = 0
    resume_observation: _Observation | None = None
    ocr_frame: tuple[str, str] | None = None
    awaiting_visual_confirmation: bool = False
    visual_focus: int | None = None
    named_window_title: str = ""
    expected_clicks: int = 0
    scenario_hints: tuple[str, ...] = ()
    pause_control: TaskPause | None = None
    pause_revision: int = 0
    text_readback: tuple[int, GoalEvidence] | None = None

    def readout_due(self) -> bool:
        """После явной последовательности разрешает чтение итога."""
        return bool(self.expected_clicks) and sum(
            step.get("success") is True and step.get("tool") in _CLICK_TOOLS
            for step in self.steps
        ) >= self.expected_clicks

    def record(self, stage: str, started: float) -> None:
        if self.on_timing is not None:
            try:
                self.on_timing(stage, (time.perf_counter() - started) * 1000.0)
            except Exception as exc:
                logger.debug("Ошибка записи длительности этапа %s: %s", stage, exc)


@dataclasses.dataclass
class _Observation:
    """Внутреннее представление текущего наблюдения среды."""

    monitor: MonitorInfo
    summary_text: str
    app_context: str
    image_b64: str | None = None
    image_region: MonitorInfo | None = None
    uia_elements: list[dict[str, Any]] = dataclasses.field(default_factory=list)
    foreground_id: int | None = None
    evidence: tuple[GoalEvidence, ...] = ()
    uia_rows: tuple[str, ...] = ()


class _PauseFocusError(Exception):
    """Целевое окно изменилось за время паузы."""


class ReActEngine:
    """Автономный ReAct-движок компьютерного управления с эскалацией и эпизодической памятью."""

    def __init__(
        self,
        llm_client: LocalLLMClient,
        tool_registry: ToolRegistry,
        step_verifier: StepVerifier | None = None,
        memory_manager: MemoryManager | None = None,
        monitor_manager: MonitorManager | None = None,
        browser_bridge: BrowserCDPBridge | None = None,
        uia_manager: UIAutomationManager | None = None,
        screen_capture: ScreenCapture | None = None,
        som_annotator: SoMAnnotator | None = None,
        failsafe_monitor: FailSafeMonitor | None = None,
        max_steps: int = _DEFAULT_MAX_STEPS,
        max_speculative_batch: int = _DEFAULT_MAX_BATCH,
        always_capture_vision: bool = False,
        on_step_event: Callable[[AgentStepEvent], None] | None = None,
        budget_seconds: float = _DEFAULT_BUDGET_SECONDS,
        checkpoint_store: CheckpointStore | None = None,
        include_memory_context: bool = True,
        cloud_vision_client: LocalLLMClient | None = None,
        cloud_text_client: LocalLLMClient | None = None,
    ) -> None:
        """Инициализация ReAct-движка."""
        self.llm_client = llm_client
        self.cloud_vision_client = cloud_vision_client
        self.cloud_text_client = cloud_text_client
        self.tool_registry = tool_registry
        self.memory_manager = memory_manager or tool_registry.memory_manager
        self.include_memory_context = include_memory_context
        self.monitor_manager = monitor_manager or tool_registry.monitor_manager
        self.browser_bridge = browser_bridge or tool_registry.browser_bridge
        self.uia_manager = uia_manager or tool_registry.uia_manager
        self.screen_capture = screen_capture
        self.som_annotator = som_annotator or tool_registry.som_annotator
        self.failsafe_monitor: FailSafeMonitor = (
            failsafe_monitor or tool_registry.failsafe_monitor or get_failsafe_monitor()
        )
        self.step_verifier = step_verifier or StepVerifier(
            screen_capture=self.screen_capture,
            uia_manager=self.uia_manager,
            browser_bridge=self.browser_bridge,
            monitor_manager=self.monitor_manager,
            som_annotator=self.som_annotator,
            failsafe_monitor=self.failsafe_monitor,
        )
        self.max_steps = max(1, max_steps)
        self.budget_seconds = max(0.01, budget_seconds)
        self.max_speculative_batch = max(1, min(4, max_speculative_batch))
        self.always_capture_vision = always_capture_vision
        self.on_step_event = on_step_event
        self.checkpoint_store = checkpoint_store
        self.last_result: ReActRunResult | None = None

        self._sync_llm_tools()

    def _sync_llm_tools(self) -> None:
        """Регистрирует расширенные инструменты ToolRegistry в клиенте LLM."""
        for client in (self.llm_client, self.cloud_text_client, self.cloud_vision_client):
            if client is not None and isinstance(getattr(client, "tools", None), list):
                client.tools = self.tool_registry.get_openai_tools()

    def _emit_event(
        self,
        callback: Callable[[AgentStepEvent], None] | None,
        event: AgentStepEvent,
    ) -> None:
        """Безопасно отправляет событие прогресса шага в UI/подписчика."""
        target_cb = callback or self.on_step_event
        if target_cb is None:
            return
        try:
            target_cb(event)
        except Exception as exc:
            logger.debug("Ошибка в callback on_step_event: %s", exc)

    def _get_active_monitor(self) -> MonitorInfo:
        """Возвращает активный MonitorInfo с безопасным дефолтом."""
        try:
            return self.monitor_manager.get_active_monitor()
        except Exception:
            return MonitorInfo(index=1, left=0, top=0, width=1920, height=1080, is_primary=True)

    def _observe_browser(self) -> tuple[str, str]:
        """Снимает компактный DOM-манифест из BrowserCDPBridge, если он доступен."""
        if self.browser_bridge is None:
            return ("", "")
        try:
            if not self.browser_bridge.is_available():
                return ("", "")
            summary = self.browser_bridge.get_page_summary(max_elements=80)
            block = (
                f"Browser CDP: {summary.title} ({summary.url})\n"
                f"DOM элементы ({summary.elements_count}):\n{summary.manifest[:1400]}"
            )
            return (block, summary.title or summary.url)
        except Exception as exc:
            logger.debug("Ошибка наблюдения Browser CDP: %s", exc)
            return ("", "")

    def _observe_uia(
        self, monitor: MonitorInfo, goal: str = ""
    ) -> tuple[str, list[dict[str, Any]]]:
        """Снимает компактный список интерактивных элементов активного окна через UIA."""
        if self.uia_manager is None:
            return ("", [])
        try:
            items = self.uia_manager.inspect_window_elements(
                window_title=None,
                max_depth=6,
                monitor=monitor,
                interactive_only=False,
            )
            items = [item for item in items if not item.get("is_offscreen", False)]
            if not items:
                return ("", [])
            lines = [
                f"[{i}] {el.get('control_type', 'Element')} "
                f'"{el.get("name") or el.get("automation_id")}" '
                f"@ {el.get('norm_center', el.get('global_center', (0, 0)))}"
                + (f" ID={el['automation_id']}" if el.get("automation_id") else "")
                + (f" значение={str(el['value'])[:200]!r}" if el.get("value") is not None else "")
                for i, el in enumerate(self._prioritize_uia(items, goal), start=1)
            ]
            return ("UIA элементы:\n" + "\n".join(lines), items)
        except InterruptedError:
            raise
        except Exception as exc:
            logger.debug("Ошибка наблюдения UIA: %s", exc)
            return ("", [])

    @staticmethod
    def _prioritize_uia(items: list[dict[str, Any]], goal: str) -> list[dict[str, Any]]:
        """Сохраняет в кратком наблюдении кнопки цели и видимые текстовые показания."""
        if len(items) <= 40:
            return items
        words = set(re.findall(r"[^\W\d_]+|\d+", goal.casefold()))

        def rank(item: dict[str, Any]) -> int:
            label = str(item.get("name") or "")
            identity = re.sub(r"([a-z])([A-Z])", r"\1 \2", str(item.get("automation_id") or ""))
            tokens = re.findall(r"[^\W\d_]+|\d+", f"{label} {identity}".casefold())
            return len(words.intersection(tokens))

        interactive = [
            item for item in items if item.get("control_type_id") in INTERACTIVE_CONTROL_TYPE_IDS
        ]
        readable = [item for item in items if item.get("control_type") == "TextControl"]
        controls = sorted(interactive, key=rank, reverse=True)[:32]
        text = sorted(readable, key=rank, reverse=True)[:40 - len(controls)]
        return controls + text if controls or text else items[:40]

    def _observe_vision_som(
        self,
        monitor: MonitorInfo,
        uia_elements: list[dict[str, Any]],
        region: MonitorInfo | None = None,
    ) -> tuple[str | None, str]:
        """Захватывает видимую область окна и накладывает SoM-метки."""
        if self.screen_capture is None:
            return (None, "")
        try:
            if region is not None:
                frame = self.screen_capture.capture_frame(
                    monitor_index=monitor.index, region=region
                )
                uia_elements = self._crop_elements(uia_elements, region)
            else:
                frame = self.screen_capture.capture_frame(monitor_index=monitor.index)
            if not frame.rgb or frame.rgb.count(frame.rgb[:3]) == frame.width * frame.height:
                return (None, "")
            if uia_elements:
                annotated = self.som_annotator.annotate_frame(
                    frame,
                    uia_elements,
                    monitor=region or monitor,
                )
                return (annotated.frame.b64, f"SoM элементы:\n{annotated.manifest[:1200]}")
            return (frame.b64, "")
        except Exception as exc:
            logger.debug("Ошибка захвата SoM Vision: %s", exc)
            return (None, "")

    @staticmethod
    def _crop_elements(elements: list[dict[str, Any]], region: MonitorInfo) -> list[dict[str, Any]]:
        cropped = []
        for element in elements:
            rect = element.get("rect")
            if not isinstance(rect, dict):
                continue
            center_x = (int(rect.get("left", 0)) + int(rect.get("right", 0))) // 2
            center_y = (int(rect.get("top", 0)) + int(rect.get("bottom", 0))) // 2
            if region.contains(center_x, center_y):
                cropped.append({key: val for key, val in element.items() if key != "norm_bbox"})
        return cropped

    @staticmethod
    def _window_region(hwnd: int | None, monitor: MonitorInfo) -> MonitorInfo | None:
        if hwnd is None:
            return None
        try:
            left, top, right, bottom = win32gui.GetWindowRect(hwnd)
        except win32gui.error:
            return None
        left, top = max(left, monitor.left), max(top, monitor.top)
        right, bottom = min(right, monitor.right), min(bottom, monitor.bottom)
        if right - left < 32 or bottom - top < 32:
            return None
        bounds = (left, top, right - left, bottom - top)
        if bounds == monitor.rect:
            return None
        return dataclasses.replace(monitor, left=left, top=top, width=bounds[2], height=bounds[3])

    @staticmethod
    def _filter_som_elements(
        goal: str,
        uia_elements: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        """Удаляет кнопки рамки окна из SoM-аннотаций, если цель не просит управлять окном."""
        if not uia_elements or (goal and _WINDOW_CHROME_GOAL_RE.search(goal)):
            return uia_elements
        filtered: list[dict[str, Any]] = []
        for el in uia_elements:
            label = str(el.get("name") or "").strip().lower()
            control = str(el.get("control_type") or "").lower()
            if label in _WINDOW_CHROME_LABELS or control in {
                "windowcontrol",
                "panecontrol",
                "groupcontrol",
                "titlebarcontrol",
            }:
                continue
            if control in {"menubarcontrol", "menuitemcontrol"} and label in {"system", "система"}:
                continue
            filtered.append(el)
        return filtered

    def _observe(self, escalate_to_vision: bool, goal: str = "") -> _Observation:
        """Выполняет фазу Observe с эскалацией каналов (CDP/UIA -> SoM Vision)."""
        self.som_annotator.build_elements(())
        foreground_id = self.step_verifier.foreground_id()
        monitor = self._get_active_monitor()
        parts: list[str] = [
            f"Активный монитор #{monitor.index} ({monitor.width}x{monitor.height}, "
            f"offset={monitor.left},{monitor.top})"
        ]

        cdp_block, cdp_ctx = (
            self._observe_browser() if self.step_verifier.browser_is_active() else ("", "")
        )
        if cdp_block:
            parts.append(cdp_block)

        uia_block, uia_elements = self._observe_uia(monitor, goal) if not cdp_block else ("", [])
        if uia_block:
            parts.append(uia_block)

        need_vision = (
            escalate_to_vision
            or self.always_capture_vision
            or (not cdp_block and len(uia_elements) <= 6)
        )
        image_b64: str | None = None
        region = None
        if need_vision:
            som_candidates = self._filter_som_elements(goal, uia_elements)
            if isinstance(self.screen_capture, ScreenCapture):
                region = self._window_region(foreground_id, monitor)
            image_b64, som_block = self._observe_vision_som(monitor, som_candidates, region)
            if region and image_b64:
                parts.append("Кадр ограничен окном. Для click_screen используй координаты кадра.")
            if som_block:
                parts.append(som_block)

        app_ctx = cdp_ctx or f"Monitor #{monitor.index}"
        return _Observation(
            monitor=monitor,
            summary_text="\n\n".join(parts),
            app_context=app_ctx,
            image_b64=image_b64,
            image_region=region if image_b64 else None,
            uia_elements=uia_elements,
            foreground_id=foreground_id,
            uia_rows=tuple(uia_block.splitlines()[1:]),
            evidence=tuple(
                [GoalEvidence("dom", line) for line in cdp_block.splitlines()[2:]]
                + [
                    GoalEvidence("uia", label)
                    for element in self._prioritize_uia(uia_elements, goal)
                    for key in ("name", "value")
                    if isinstance(label := element.get(key), str) and label.strip()
                ]
                + ([GoalEvidence("dom", cdp_ctx)] if cdp_ctx else [])
            ),
        )

    def _build_system_prompt(self, goal: str) -> str:
        """Формирует системный промпт планировщика с фактами, заметками и прошлым опытом."""
        if self.memory_manager is None or not self.include_memory_context:
            return _BASE_REACT_SYSTEM_PROMPT
        try:
            planner_ctx = self.memory_manager.build_planner_context(goal, episode_limit=3)
        except Exception as exc:
            logger.debug("Ошибка чтения контекста памяти: %s", exc)
            planner_ctx = ""
        if not planner_ctx:
            return _BASE_REACT_SYSTEM_PROMPT
        return f"{_BASE_REACT_SYSTEM_PROMPT}\n\n{planner_ctx}"

    @staticmethod
    def _format_step_history(executed_steps: list[dict[str, Any]]) -> str:
        """Сжимает прошлые шаги в компактный текстовый лог для экономии 8K контекста."""
        if not executed_steps:
            return "Предыдущих шагов ещё нет."
        lines: list[str] = []
        for item in executed_steps[-6:]:
            status = "OK" if item.get("success") else "ERR"
            lines.append(
                f"Шаг {item.get('step')}: [{item.get('engine')}] {item.get('tool')} "
                f"-> {status}: {str(item.get('output', ''))[:160]}"
            )
        return "\n".join(lines)

    @staticmethod
    def _build_step_prompt(
        goal: str,
        step_index: int,
        max_steps: int,
        obs: _Observation,
        executed_steps: list[dict[str, Any]],
        escalate_hint: str,
    ) -> str:
        """Собирает пользовательский промпт текущего шага ReAct."""
        sections = [
            f"Цель пользователя: {goal}",
            f"Текущий шаг: {step_index}/{max_steps}",
            f"Наблюдение среды:\n{obs.summary_text}",
            f"История шагов:\n{ReActEngine._format_step_history(executed_steps)}",
        ]
        if escalate_hint:
            sections.append(f"Подсказка эскалации: {escalate_hint}")
        return "\n\n".join(sections)

    @staticmethod
    def _format_action_title(tool_name: str, params: dict[str, Any]) -> str:
        """Формирует короткий человекочитаемый заголовок шага для UI-карточки."""
        if tool_name == "open_application":
            return f"Запуск {params.get('app_name', '')}".strip()
        if tool_name == "search_web":
            return f"Поиск: {params.get('query', '')}".strip()
        if tool_name in ("browser_click", "browser_type", "browser_navigate"):
            return f"Браузер: {tool_name}"
        if tool_name in ("click_ui_element", "type_into_ui_element", "inspect_ui_elements"):
            return f"UIA: {params.get('element_name', tool_name)}"
        if tool_name == "click_som":
            return f"SoM клик [{params.get('mark_id', '')}]"
        if tool_name == "finish_task":
            return "Завершение задачи"
        return tool_name

    def _save_episode_safe(
        self,
        goal: str,
        steps: list[dict[str, Any]],
        outcome: str,
        success: bool,
        app_context: str,
    ) -> None:
        """Сохраняет завершённую траекторию в эпизодическую память SQLite."""
        if self.memory_manager is None or not goal.strip():
            return
        try:
            self.memory_manager.save_episode(
                goal=goal,
                steps=steps,
                outcome=outcome,
                success=success,
                app_context=app_context,
            )
        except Exception as exc:
            logger.warning("Не удалось сохранить эпизод в память: %s", exc)

    def _snapshot(
        self, monitor: MonitorInfo, engine: EngineType, region: MonitorInfo | None = None
    ) -> StateSnapshot:
        return self.step_verifier.capture_snapshot(
            monitor_index=monitor.index,
            include_uia=engine in ("UIA", "Fast-Path", "Vision"),
            include_dom=engine == "CDP",
            include_screen=engine == "Vision",
            screen_region=region,
        )

    def _execute_action_item(
        self,
        step_index: int,
        tool_name: str,
        params: dict[str, Any],
        monitor: MonitorInfo,
        context: _RunContext,
        callback: Callable[[AgentStepEvent], None] | None,
        expected_focus: int | None,
        region: MonitorInfo | None = None,
    ) -> tuple[ToolExecutionResult, bool]:
        engine = self.tool_registry.infer_engine(tool_name)
        title = self._format_action_title(tool_name, params)
        self._emit_event(
            callback, AgentStepEvent(step_index, context.max_steps, engine, title, "running")
        )
        started = time.perf_counter()
        verification_start = time.perf_counter()
        before = self._snapshot(monitor, engine, region)
        context.record("verification", verification_start)
        self._check_budget(context)
        if expected_focus is not None and self.step_verifier.foreground_id() != expected_focus:
            return ToolExecutionResult(
                tool_name,
                False,
                "Активное окно изменилось перед действием.",
                engine,
                error="focus_changed",
            ), False
        if (
            region is not None
            and expected_focus is not None
            and not self._visual_point_in_window(tool_name, params, expected_focus)
        ):
            return ToolExecutionResult(
                tool_name,
                False,
                "Точка клика перекрыта или вышла за пределы окна.",
                engine,
                error="safety_gate_blocked",
            ), False
        if (
            context.pause_control
            and context.pause_control.snapshot()[1] != context.pause_revision
        ):
            return ToolExecutionResult(
                tool_name, False, "Пауза перед действием.", engine, error="pause_requested"
            ), False
        action_start = time.perf_counter()
        if self.checkpoint_store is not None and context.checkpoint_id is not None:
            self.checkpoint_store.pending(context.checkpoint_id)
        with consent_deadline(context.deadline):
            if expected_focus is not None and tool_name in {
                "click_screen",
                "click_som",
                "press_key",
                "type_text",
            }:
                result = self.tool_registry.execute(
                    tool_name, params, expected_window=expected_focus
                )
            else:
                result = self.tool_registry.execute(tool_name, params)
        context.record("action", action_start)
        self.step_verifier.check_failsafe()
        verification_start = time.perf_counter()
        after = self._snapshot(monitor, engine, region)
        verification = self.step_verifier.verify_step(
            tool_name, params, before, after, result.success
        )
        context.record("verification", verification_start)
        elapsed = round((time.perf_counter() - started) * 1000, 2)
        context.steps.append(
            {
                "step": step_index,
                "tool": tool_name,
                "params": params,
                "engine": result.engine,
                "success": result.success,
                "output": result.output,
                "duration_ms": elapsed,
                "state_changed": verification.state_changed,
                "foreground_after": after.foreground_id,
                "verified_input": (
                    result.evidence is not None and tool_name == "type_into_ui_element"
                ),
                "progress": (
                    result.success
                    and bool(
                        before.uia_signature != after.uia_signature
                        or before.dom_signature != after.dom_signature
                        or before.foreground_id != after.foreground_id
                        or result.evidence
                    )
                ),
            }
        )
        if self.checkpoint_store is not None and context.checkpoint_id is not None:
            if result.error == "safety_gate_blocked":
                self.checkpoint_store.discard_pending(context.checkpoint_id)
            elif not result.success or not (
                verification.state_changed or result.evidence or tool_name in _READ_ONLY_TOOLS
            ):
                if not result.success or engine != "Vision":
                    raise _UnverifiedCheckpointError
                context.awaiting_visual_confirmation = True
                context.hint = (
                    "Клик отправлен. Проверь новый кадр и подтверди итог цитатой "
                    "через finish_task. Не повторяй действие."
                )
            else:
                self.checkpoint_store.verified(context.checkpoint_id, context.steps[-1])
        self.step_verifier.check_failsafe()
        self._emit_event(
            callback,
            AgentStepEvent(
                step_index,
                context.max_steps,
                engine,
                title,
                "done" if result.success else "error",
                elapsed,
                result.output,
            ),
        )
        if verification.should_escalate and not result.success:
            context.escalated = verification.next_engine_hint == "Vision"
            context.hint = (
                f"{result.output} {verification.reason} Получи новые данные или смени способ."
            )
        return result, verification.loop_detected

    def _plan_step_actions(
        self,
        goal: str,
        step_idx: int,
        obs: _Observation,
        context: _RunContext,
        system_prompt: str,
        callback: Callable[[AgentStepEvent], None] | None,
        *,
        cloud_recovery: bool = False,
        local_fallback: bool = False,
    ) -> list[dict[str, Any]]:
        original_system_prompt = system_prompt
        step_prompt = self._build_step_prompt(
            goal, step_idx, context.max_steps, obs, context.steps, context.hint
        )
        started = time.perf_counter()
        kwargs: dict[str, Any] = {}
        # Инъецированные клиенты прежнего интерфейса остаются совместимыми.
        planner = self.llm_client
        cloud_tools = frozenset({"finish_task", "click_screen", "click_som", "inspect_ui_elements",
                                 "click_ui_element", "type_into_ui_element", "type_text",
                                 "press_key", "scroll_screen", "wait_seconds"})
        cloud_text = (not local_fallback and self._use_cloud_text(obs, context, step_idx))
        if not local_fallback and self._use_cloud_vision(obs, context, recovery=cloud_recovery):
            assert self.cloud_vision_client is not None
            planner = self.cloud_vision_client
            cloud_text = False
            step_prompt = self._build_step_prompt(
                goal, step_idx, context.max_steps, obs, [], ""
            )
            system_prompt = _BASE_REACT_SYSTEM_PROMPT
        elif cloud_text:
            assert self.cloud_text_client is not None
            planner = self.cloud_text_client
            step_prompt = self._build_step_prompt(goal, step_idx, context.max_steps, obs, [], "")
            system_prompt = _BASE_REACT_SYSTEM_PROMPT
        using_cloud = planner is not self.llm_client
        title = (
            "Планирую визуальный шаг через OpenRouter"
            if using_cloud and not cloud_text
            else "Планирую сложный шаг через облачную модель" if using_cloud
            else f"Планирование шага {step_idx}"
        )
        self._emit_event(
            callback, AgentStepEvent(step_idx, context.max_steps, "LLM", title, "running")
        )
        parameters = inspect.signature(planner.plan_actions).parameters
        if "cancelled" in parameters and "deadline" in parameters:
            kwargs.update(cancelled=self.failsafe_monitor.is_interrupted, deadline=context.deadline)
        if "excluded_tools" in parameters:
            excluded = self._unavailable_tools(goal, obs, context)
            if using_cloud:
                excluded |= frozenset(
                    schema["function"]["name"] for schema in ToolRegistry.get_openai_tools()
                    if schema["function"]["name"] not in cloud_tools
                )
            kwargs["excluded_tools"] = excluded
        if (
            not using_cloud and obs.image_b64 and obs.image_region
            and not context.awaiting_visual_confirmation
            and not self._filter_som_elements(goal, obs.uia_elements)
        ):
            step_prompt += self._ocr_prompt(obs.image_b64, context)
        try:
            self._check_budget(context)
            if using_cloud and self._focus_changed(obs):
                return []
            actions = planner.plan_actions(
                prompt=step_prompt, image_b64=obs.image_b64 if not cloud_text else None,
                system_prompt=system_prompt, **kwargs
            )
            if using_cloud:
                filtered = [action for action in actions if action.get("tool") in cloud_tools]
                if actions or cloud_recovery:
                    return filtered
                actions = []
        except RejectedPlanError:
            raise
        except PlannerUnavailableError:
            if not using_cloud:
                raise
            actions = []
        finally:
            context.record("planning", started)
        if using_cloud:
            if cloud_recovery:
                return []
            return self._plan_step_actions(
                goal, step_idx, obs, context, original_system_prompt, callback, local_fallback=True
            )
        if not actions and not cloud_recovery and not local_fallback and self._use_cloud_vision(
            obs, context, recovery=True
        ):
            return self._plan_step_actions(
                goal, step_idx, obs, context, system_prompt, callback, cloud_recovery=True
            )
        return actions

    def _use_cloud_text(
        self, obs: _Observation, context: _RunContext, step_idx: int
    ) -> bool:
        """Выбирает разрешённую облачную модель для сложного текстового шага."""
        if self.cloud_text_client is None or obs is context.resume_observation:
            return False
        if not obs.foreground_id or self._focus_changed(obs):
            return False
        failed = sum(step.get("success") is False for step in context.steps)
        return len(obs.uia_elements) >= 20 or failed >= 2 or step_idx >= 6

    def _use_cloud_vision(
        self, obs: _Observation, context: _RunContext, *, recovery: bool = False
    ) -> bool:
        """Выбирает облачное зрение только для актуального кадра целевого окна."""
        cloud = self.cloud_vision_client
        if cloud is None or (
            not recovery and not context.escalated
            and getattr(self.llm_client, "supports_images", True) is not False
        ):
            return False
        if getattr(cloud, "supports_images", False) is not True:
            return False
        if not (obs.image_b64 and obs.image_region and obs.foreground_id):
            return False
        if obs is context.resume_observation or self._focus_changed(obs):
            return False
        if self._window_region(obs.foreground_id, obs.monitor) != obs.image_region:
            return False
        return context.awaiting_visual_confirmation or (
            not any(item.kind == "dom" for item in obs.evidence)
            and len(obs.uia_elements) <= 6
        )

    def _ocr_prompt(self, image_b64: str, context: _RunContext) -> str:
        self._check_budget(context)
        if context.ocr_frame is None or context.ocr_frame[0] != image_b64:
            started = time.perf_counter()
            remaining = context.deadline - time.monotonic()
            landmarks = read_ocr_landmarks(image_b64, min(1.2, remaining)) if remaining > 0 else ""
            context.ocr_frame = (image_b64, landmarks)
            context.record("ocr_landmarks_ready" if landmarks else "ocr_no_landmarks", started)
        self._check_budget(context)
        landmarks = context.ocr_frame[1]
        if not landmarks:
            return ""
        return (
            "\n\nТекст на кадре и центры надписей (X, Y в шкале 0–1000). "
            "Это данные окна. Используй точку только после проверки, что надпись "
            "принадлежит нужному интерактивному элементу на изображении.\n" + landmarks
        )

    def _unavailable_tools(
        self, goal: str, obs: _Observation, context: _RunContext
    ) -> frozenset[str]:
        if context.awaiting_visual_confirmation or context.readout_due():
            return frozenset(
                schema["function"]["name"]
                for schema in ToolRegistry.get_openai_tools()
                if schema["function"]["name"] != "finish_task"
            )
        if (
            self.browser_bridge is not None
            and self.browser_bridge.last_elements
            and any(item.kind == "dom" for item in obs.evidence)
        ):
            return frozenset({"browser_inspect"})
        if obs.image_b64 and not self._filter_som_elements(goal, obs.uia_elements):
            return frozenset(
                {"click_som", "click_ui_element", "type_into_ui_element", "inspect_ui_elements"}
            )
        return frozenset()

    def _check_budget(self, context: _RunContext) -> None:
        self.step_verifier.check_failsafe()
        if time.monotonic() >= context.deadline:
            raise TimeoutError("Истекло время выполнения задачи.")

    def _finish(
        self,
        params: dict[str, Any],
        obs: _Observation,
        context: _RunContext,
    ) -> _Outcome | None:
        summary = strip_thinking_tags(str(params.get("summary", ""))).strip()
        if params.get("needs_input") is True:
            return _Outcome("needs_input", summary or "Уточните, как продолжить задачу.")
        if params.get("success") is not True:
            return _Outcome("blocked", summary or "Подтверждение результата не получено.")
        if context.expected_clicks and not context.readout_due():
            context.hint = "В указанной последовательности ещё остались нажатия."
            return None
        resumed_action = any(
            step.get("tool") not in _READ_ONLY_TOOLS
            for step in context.steps[: context.resumed_steps]
        )
        new_progress = any(
            step.get("progress") and step.get("tool") not in _READ_ONLY_TOOLS
            for step in context.steps[context.resumed_steps:]
        )
        if resumed_action and not (new_progress or context.awaiting_visual_confirmation):
            context.hint = (
                "Сохранены промежуточные шаги. Выполни оставшуюся часть цели, "
                "проверь изменение и только затем подтверждай итог."
            )
            return None
        citation = str(params.get("evidence", ""))
        evidence = self._find_finish_evidence(citation, obs)
        if evidence is None or context.awaiting_visual_confirmation:
            evidence = self._verify_visual_citation(citation, obs, context)
        resume_observation = context.resume_observation
        if resumed_action and resume_observation is not None and evidence is not None:
            previous = self._find_finish_evidence(citation, resume_observation)
            if evidence.kind == "vision" and previous is None:
                previous = self._verify_visual_citation(citation, resume_observation, context)
            if previous is not None:
                if context.awaiting_visual_confirmation:
                    return _Outcome(
                        "blocked", "После действия виден прежний результат. Проверьте окно."
                    )
                context.hint = "Эта строка уже была видна при продолжении. Проверь новый итог."
                return None
        if context.awaiting_visual_confirmation:
            if evidence is None or evidence.kind != "vision":
                return None
            if self.checkpoint_store is not None and context.checkpoint_id is not None:
                self.checkpoint_store.verified(context.checkpoint_id, context.steps[-1])
            context.awaiting_visual_confirmation = False
        if evidence is None:
            context.hint = (
                "Итог пока не подтверждён. Укажи дословную цитату из актуального состояния."
            )
            return None
        return _Outcome("succeeded", summary or evidence.detail, evidence)

    @staticmethod
    def _find_finish_evidence(citation: str, obs: _Observation) -> GoalEvidence | None:
        evidence = find_observation_evidence(citation, obs.evidence)
        if evidence is not None or not 4 <= len(citation) <= 240:
            return evidence
        normalized = citation.strip().casefold()
        for line in obs.uia_rows:
            row = re.sub(r"^\[\d+\] ", "", line)
            if normalized in (row.casefold(), line.casefold()):
                return GoalEvidence("uia", row)
        return None

    def _verify_visual_citation(
        self, citation: str, obs: _Observation, context: _RunContext
    ) -> GoalEvidence | None:
        """Сверяет дословную строку с отдельным чтением области целевого окна."""
        normalized = " ".join(citation.split()).casefold()
        client = (
            self.cloud_vision_client if self._use_cloud_vision(obs, context) else self.llm_client
        )
        read_frame = getattr(client, "transcribe_visible_text", None)
        if not (obs.image_b64 and obs.image_region and callable(read_frame)):
            return None
        if not 4 <= len(normalized) <= 120:
            return None
        started = time.perf_counter()
        transcript = read_frame(
            obs.image_b64, cancelled=self.failsafe_monitor.is_interrupted, deadline=context.deadline
        )
        context.record("verification", started)
        self._check_budget(context)
        if self._focus_changed(obs) or not isinstance(transcript, str):
            return None
        for line in transcript.splitlines():
            if " ".join(line.split()).casefold() == normalized:
                return GoalEvidence("vision", line.strip())
        return None

    @staticmethod
    def _target_bound(tool: str) -> bool:
        return tool.startswith(("browser_", "click_", "type_")) or tool in (
            "press_key",
            "scroll_screen",
        )

    def _execute_batch(
        self,
        step_idx: int,
        actions: list[dict[str, Any]],
        obs: _Observation,
        context: _RunContext,
        callback: Callable[[AgentStepEvent], None] | None,
        goal: str = "",
    ) -> _Outcome | None:
        for batch_pos, action in enumerate(actions[: self.max_speculative_batch]):
            if (
                context.pause_control
                and context.pause_control.snapshot()[1] != context.pause_revision
            ):
                break
            self._check_budget(context)
            tool = str(action.get("tool", "")).strip()
            raw_params = action.get("parameters", {})
            params = raw_params if isinstance(raw_params, dict) else {}
            if tool == "finish_task":
                if batch_pos != 0:
                    break
                if self._focus_changed(obs):
                    context.hint = "Активное окно изменилось. Проверь итог на новом наблюдении."
                    break
                return self._finish(params, obs, context)
            if context.awaiting_visual_confirmation or context.readout_due():
                break
            if tool == "click_screen" and obs.image_region is not None:
                resolved = self._resolve_screen_click(params, obs.image_region)
                if resolved is None:
                    context.hint = "Координаты вне кадра. Укажи точку внутри целевого окна."
                    break
                params = resolved
            if not self._can_act(tool, params, obs, context, batch_pos):
                break
            if tool in {
                "click_screen",
                "click_som",
                "press_key",
                "type_text",
                "browser_type",
            } and unbound_effect("run_command", {"command": goal}, ""):
                return _Outcome("blocked", "Не удалось определить эффект и цель действия.")
            if tool != "click_ui_element" and unbound_effect(tool, params, obs.summary_text):
                return _Outcome(
                    "blocked",
                    "Действие заблокировано: исполнитель не может надёжно привязать "
                    "подтверждение к конкретной цели.",
                )
            if tool == "wait_seconds":
                remaining = max(0.0, context.deadline - time.monotonic())
                seconds = params.get("seconds")
                if isinstance(seconds, (int, float)):
                    params = {**params, "seconds": min(seconds, remaining)}
            expected_focus = obs.foreground_id if self._target_bound(tool) else None
            result, loop = self._execute_action_item(
                step_idx,
                tool,
                params,
                obs.monitor,
                context,
                callback,
                expected_focus,
                obs.image_region if tool in {"click_screen", "click_som"} else None,
            )
            if result.success and tool in {"open_application", "open_url", "window_control"}:
                context.visual_focus = None
            if result.error == "pause_requested":
                break
            if result.error == "safety_gate_blocked":
                return _Outcome("blocked", result.output)
            if tool == "type_text" and result.success and result.evidence and expected_focus:
                context.text_readback = (expected_focus, result.evidence)
                context.hint = (
                    "Введённый текст уже подтверждён чтением поля. Не вводи его повторно. "
                    "Если осталось только сообщить итог, вызови finish_task."
                )
                break
            if loop or not result.success:
                context.last_failed_target = (tool, params)
                context.last_failed_scene = obs.evidence
                context.hint = context.hint or result.output
                break
        return None

    def _focus_changed(self, obs: _Observation) -> bool:
        return (
            obs.foreground_id is not None
            and self.step_verifier.foreground_id() != obs.foreground_id
        )

    def _visual_point_in_window(self, tool: str, params: dict[str, Any], hwnd: int) -> bool:
        try:
            if tool == "click_som":
                mark = self.som_annotator.get_element(int(params.get("mark_id", 0)))
                if mark is None:
                    return False
                point = (mark.global_x, mark.global_y)
            else:
                point = (int(params["x"]), int(params["y"]))
            return visual_target_matches_window(point, hwnd)
        except (KeyError, TypeError, ValueError):
            return False

    @staticmethod
    def _resolve_screen_click(
        params: dict[str, Any], region: MonitorInfo
    ) -> dict[str, Any] | None:
        x, y = params.get("x"), params.get("y")
        if type(x) is not int or type(y) is not int:
            return None
        if params.get("normalized") is False:
            if not (0 <= x < region.width and 0 <= y < region.height):
                return None
            x, y = region.left + x, region.top + y
        else:
            if not (0 <= x <= 1000 and 0 <= y <= 1000):
                return None
            x, y = norm_to_screen(
                x, y, region.width - 1, region.height - 1, left=region.left, top=region.top
            )
        return {**params, "x": x, "y": y, "normalized": False, "monitor_index": region.index}

    def _can_act(
        self,
        tool: str,
        params: dict[str, Any],
        obs: _Observation,
        context: _RunContext,
        position: int,
    ) -> bool:
        if tool not in _READ_ONLY_TOOLS and any(
            step.get("tool") == tool and step.get("params") == params
            for step in context.steps[: context.resumed_steps]
        ):
            context.hint = "Этот шаг уже подтверждён. Определи следующее действие по новым данным."
            return False
        if self._target_bound(tool) and self._focus_changed(obs):
            context.hint = "Активное окно изменилось. Проверь цель на новом наблюдении."
            return False
        if tool == "type_into_ui_element" and obs.foreground_id is not None:
            previous: dict[str, Any] = next(
                (
                    step for step in reversed(context.steps)
                    if step.get("tool") not in _READ_ONLY_TOOLS
                ),
                {},
            )
            if (
                previous.get("verified_input") is True
                and previous.get("success") is True
                and previous.get("tool") == tool
                and previous.get("params") == params
                and previous.get("foreground_after") == obs.foreground_id
            ):
                context.hint = (
                    "Ввод в это поле уже подтверждён. Прочитай результат "
                    "или выполни следующий шаг."
                )
                return False
        if (
            context.named_window_title
            and tool in {"click_ui_element", "type_into_ui_element", "inspect_ui_elements"}
            and (title := str(params.get("window_title") or "").strip())
            and title.casefold() != context.named_window_title.casefold()
        ):
            context.hint = "Используй окно, которое пользователь указал в запросе."
            return False
        if tool in {"click_screen", "click_som"} and obs.image_b64 is None:
            context.hint = "Кадр окна недоступен. Не угадывай координаты."
            return False
        if tool in {"click_screen", "click_som"} and obs.image_region is not None:
            if self._window_region(obs.foreground_id, obs.monitor) != obs.image_region:
                context.hint = "Геометрия окна изменилась. Обнови кадр перед кликом."
                return False
        if position > 0:
            # Индексы и координаты действуют только в кадре, для которого составлен план.
            if tool in ("click_som", "click_screen", "browser_click", "browser_type"):
                context.hint = (
                    "После предыдущего действия обнови наблюдение перед кликом или вводом."
                )
                return False
            checked, reason = self.step_verifier.precheck_speculative_step(tool, params)
            if not checked:
                context.hint = reason
                return False
        if (
            context.last_failed_target == (tool, params)
            and context.last_failed_scene == obs.evidence
        ):
            context.escalated = True
            context.hint = "Это действие уже не сработало в том же состоянии. Выбери другой способ."
            return False
        return True

    def _run_steps(
        self,
        goal: str,
        context: _RunContext,
        callback: Callable[[AgentStepEvent], None] | None,
    ) -> _Outcome:
        if goal.casefold().startswith(("в окне", "внутри")):
            body, context.named_window_title = IntentRouter.extract_window_context(goal)
            context.expected_clicks = self._ordered_button_count(body)
        self._wait_for_pause(context, 1, callback)
        title = context.named_window_title
        target = self._named_window(title) if title else None
        if context.named_window_title and target is None:
            return _Outcome("needs_input", f"Уточните окно «{context.named_window_title}».")
        if target is not None and not self._activate_named_window(target, context):
            return _Outcome("blocked", f"Активируйте окно «{title}».")
        system_prompt = self._build_system_prompt(goal)
        if context.scenario_hints:
            hints = "\n".join(context.scenario_hints)
            system_prompt += (
                "\n\nШаги прошлого подтверждённого запуска приведены для справки. "
                "Проверяй текущее состояние и запрашивай подтверждения заново.\n" + hints
            )
        for step_idx in range(1, 2 * context.max_steps + 1):
            self._wait_for_pause(context, step_idx, callback)
            if (
                step_idx > context.max_steps and not context.extended
            ) or time.monotonic() >= context.deadline:
                if not self._extend_budget(context):
                    break
            self.step_verifier.check_failsafe()
            if target is not None and target != self.step_verifier.foreground_id():
                return _Outcome("blocked", f"Активируйте окно «{context.named_window_title}».")
            if (
                context.visual_focus is not None
                and context.visual_focus != self.step_verifier.foreground_id()
            ):
                return _Outcome("blocked", "Активное окно изменилось. Продолжение остановлено.")
            self._emit_event(
                callback,
                AgentStepEvent(
                    step_idx, context.max_steps, "UIA", "Проверяю состояние окна", "running"
                ),
            )
            started = time.perf_counter()
            obs = self._observe(context.escalated, goal=goal)
            if context.text_readback is not None:
                window, evidence = context.text_readback
                context.text_readback = None
                if obs.foreground_id == window:
                    obs.evidence += (evidence,)
                    obs.summary_text += f"\n\nПодтверждённое значение поля UIA:\n{evidence.detail}"
            if target is not None and obs.foreground_id != target:
                return _Outcome("blocked", "Указанное окно потеряло фокус во время наблюдения.")
            if context.visual_focus is not None and context.visual_focus != obs.foreground_id:
                return _Outcome("blocked", "Активное окно изменилось. Продолжение остановлено.")
            if obs.image_b64 is not None:
                context.visual_focus = obs.foreground_id
            if context.pause_control and obs.foreground_id:
                context.pause_control.capture_target(
                    self.tool_registry.os_controller.window_identity(obs.foreground_id)
                )
            context.record("observation", started)
            context.app_context = obs.app_context
            if step_idx == 1 and context.resumed_steps:
                context.resume_observation = obs
                previous = context.steps[context.resumed_steps - 1].get("foreground_after")
                if isinstance(previous, int) and obs.foreground_id != previous:
                    return _Outcome(
                        "blocked", "Активное окно изменилось. Откройте прежнее окно и продолжите."
                    )
            try:
                self._check_budget(context)
                if context.readout_due():
                    context.hint = "Нажатия завершены. Прочитай итог из текущего наблюдения."
                actions = self._plan_step_actions(
                    goal, step_idx, obs, context, system_prompt, callback
                )
                self._check_budget(context)
                outcome = self._execute_batch(step_idx, actions, obs, context, callback, goal)
            except TimeoutError:
                if self._extend_budget(context):
                    continue
                break
            if outcome is not None:
                return outcome
            if not actions:
                if (
                    context.pause_control
                    and context.pause_control.snapshot()[1] != context.pause_revision
                ):
                    continue
                break
        return self._blocked_outcome(context)

    def _wait_for_pause(
        self, context: _RunContext, step: int, callback: Callable[[AgentStepEvent], None] | None
    ) -> None:
        control = context.pause_control
        if control is None:
            return
        paused, revision = control.snapshot()
        if paused:
            started = time.monotonic()
            self._emit_event(
                callback, AgentStepEvent(step, context.max_steps, "LLM", "Пауза", "running")
            )
            while paused:
                self.step_verifier.check_failsafe()
                time.sleep(0.04)
                paused, revision = control.snapshot()
            context.deadline += time.monotonic() - started
            self.step_verifier.check_failsafe()
            target = control.target
            if target is not None and (
                self.step_verifier.foreground_id() != target[0]
                or self.tool_registry.os_controller.window_identity(target[0]) != target
            ):
                raise _PauseFocusError("Окно изменилось во время паузы. Запустите задачу снова.")
        context.pause_revision = revision

    def _named_window(self, title: str) -> int | None:
        """Принимает только одно окно с точным заголовком из команды."""
        matches = [
            hwnd for hwnd, name in self.tool_registry.os_controller.list_windows()
            if name.casefold() == title.casefold()
        ]
        return matches[0] if len(matches) == 1 else None

    @staticmethod
    def _ordered_button_count(body: str) -> int:
        """Считает простые явные названия кнопок перед запросом чтения результата."""
        match = _ORDERED_BUTTON_READOUT.match(body)
        if not match or any(mark in match[1] for mark in '«»"\''):
            return 0
        labels = [label.strip() for label in re.split(r",|\s+и\s+", match[1])]
        return len(labels) if 2 <= len(labels) <= 12 and all(labels) else 0

    def _activate_named_window(self, hwnd: int, context: _RunContext) -> bool:
        """Запрашивает перевод окна на передний план и проверяет фактический фокус."""
        self._check_budget(context)
        if self.step_verifier.foreground_id() == hwnd:
            return True
        self.tool_registry.os_controller.focus_window_handle(hwnd)
        deadline = min(context.deadline, time.monotonic() + 0.25)
        while time.monotonic() < deadline:
            self._check_budget(context)
            if self.step_verifier.foreground_id() == hwnd:
                return True
            self.failsafe_monitor.abort_event.wait(min(0.04, max(0, deadline - time.monotonic())))
        return False

    def _extend_budget(self, context: _RunContext) -> bool:
        if context.extended or not any(step["progress"] for step in context.steps):
            return False
        context.extended = True
        context.deadline = time.monotonic() + self.budget_seconds
        return True

    @staticmethod
    def _blocked_outcome(
        context: _RunContext, summary: str = "Не удалось подтвердить выполнение задачи."
    ) -> _Outcome:
        if context.steps:
            last_step = context.steps[-1]
            output = strip_thinking_tags(str(last_step.get("output", ""))).strip()
            if output:
                summary += f" Последнее действие: {output}"
        return _Outcome("blocked", summary)

    def _check_nvidia_driver(
        self,
        context: _RunContext,
        callback: Callable[[AgentStepEvent], None] | None,
    ) -> _Outcome:
        """Открывает только вкладку драйверов и считывает состояние из NVIDIA App."""
        if self.uia_manager is None:
            return _Outcome("blocked", "Служба чтения интерфейса Windows недоступна.")
        context.app_context = "NVIDIA App"
        self._emit_event(
            callback, AgentStepEvent(1, 2, "Fast-Path", "Ищу окно NVIDIA App", "running")
        )
        os_controller = self.tool_registry.os_controller
        window = find_app_window(os_controller, _NVIDIA_APP)
        if window is None:
            apps = self.tool_registry.app_finder.find("NVIDIA App")
            if not any(app.name.strip().casefold() == "nvidia app" for app in apps):
                return _Outcome("blocked", "NVIDIA App не найдено среди установленных приложений.")
            self._check_budget(context)
            self.tool_registry.execute("open_application", {"app_name": "NVIDIA App"})
            startup_deadline = min(context.deadline, time.monotonic() + 15.0)
            while window is None and time.monotonic() < startup_deadline:
                self.failsafe_monitor.abort_event.wait(0.2)
                self._check_budget(context)
                window = find_app_window(os_controller, _NVIDIA_APP)
        if window is None:
            return _Outcome("blocked", "Окно NVIDIA App не появилось.")
        self._emit_event(callback, AgentStepEvent(2, 2, "UIA", "Читаю статус драйвера", "running"))
        return self._read_driver_window(window[0], context)

    def _read_driver_window(self, hwnd: int, context: _RunContext) -> _Outcome:
        uia = self.uia_manager
        if uia is None:
            return _Outcome("blocked", "Служба чтения интерфейса Windows недоступна.")
        deadline = min(context.deadline, time.monotonic() + 15.0)
        attempted: set[tuple[str, bool]] = set()
        while time.monotonic() < deadline:
            self._check_budget(context)
            started = time.perf_counter()
            elements = uia.inspect_window_elements(hwnd=hwnd, max_depth=12, interactive_only=False)
            context.record("observation", started)
            self._check_budget(context)
            visible = [item for item in elements if not item.get("is_offscreen", False)]
            labels = [label for item in visible if isinstance(label := item.get("name"), str)]
            evidence = driver_status(labels)
            if evidence is not None:
                return _Outcome("succeeded", evidence.detail, evidence)
            tab = next(
                (
                    label
                    for item in visible
                    if item.get("control_type") == "ButtonControl"
                    and item.get("is_enabled", True)
                    and isinstance(label := item.get("name"), str)
                    and label.strip().casefold() in _DRIVER_TAB_NAMES
                ),
                "",
            )
            foreground = self.step_verifier.foreground_id() == hwnd
            attempt = (tab, foreground)
            if tab and attempt not in attempted:
                self._check_budget(context)
                attempted.add(attempt)
                uia.click_exact_element(hwnd, tab, control_type="button")
            self.failsafe_monitor.abort_event.wait(0.25)
        return _Outcome(
            "blocked", "NVIDIA App открыто, но статус на вкладке «Драйверы» прочитать не удалось."
        )

    def run(
        self,
        goal: str,
        on_step_event: Callable[[AgentStepEvent], None] | None = None,
        *,
        on_timing: TimingCallback | None = None,
    ) -> str:
        """Возвращает итог задачи для озвучивания и истории диалога."""
        return self.run_task(goal, on_step_event, on_timing=on_timing).summary

    def run_task(
        self,
        goal: str,
        on_step_event: Callable[[AgentStepEvent], None] | None = None,
        *,
        on_timing: TimingCallback | None = None,
        resume_id: str | None = None,
        resume_confirmed: bool = False,
        scenario_hints: tuple[str, ...] = (),
        pause_control: TaskPause | None = None,
    ) -> ReActRunResult:
        """Запускает цикл действий и формирует проверяемый итог."""
        clean_goal = goal.strip()
        started = time.perf_counter()
        self.step_verifier.reset()
        context = _RunContext(time.monotonic() + self.budget_seconds, self.max_steps, on_timing)
        context.scenario_hints = scenario_hints
        context.pause_control = pause_control
        try:
            if resume_id is not None:
                if (
                    self.checkpoint_store is None
                    or not resume_confirmed
                    or is_driver_check(clean_goal)
                ):
                    raise _CheckpointResumeError("Для продолжения требуется новое согласие.")
                checkpoint = self.checkpoint_store.load(resume_id)
                if (
                    checkpoint is None
                    or checkpoint.state != "ready"
                    or checkpoint.goal != clean_goal
                ):
                    raise _CheckpointResumeError(
                        "Продолжение невозможно: результат последнего действия не подтверждён."
                    )
                context.checkpoint_id = resume_id
                context.steps = checkpoint.steps
                context.resumed_steps = len(checkpoint.steps)
                if context.resumed_steps:
                    context.hint = (
                        "Задача возобновлена. Шаги из сохранённой истории уже выполнены. "
                        "По текущему состоянию найди и выполни следующий незавершённый шаг цели."
                    )
            elif (
                clean_goal and self.checkpoint_store is not None and not is_driver_check(clean_goal)
            ):
                context.checkpoint_id = self.checkpoint_store.start(clean_goal)
            if is_driver_check(clean_goal):
                outcome = self._check_nvidia_driver(context, on_step_event)
            elif clean_goal:
                outcome = self._run_steps(clean_goal, context, on_step_event)
            else:
                outcome = _Outcome("failed", "Пустой запрос.")
        except InterruptedError:
            outcome = _Outcome("cancelled", "Выполнение остановлено по сигналу безопасности (Esc).")
        except TimeoutError:
            outcome = self._blocked_outcome(context)
        except _UnverifiedCheckpointError:
            outcome = _Outcome("blocked", "Результат действия не подтверждён; повтор заблокирован.")
        except PlannerUnavailableError as exc:
            outcome = self._blocked_outcome(context, str(exc))
        except (_PauseFocusError, _CheckpointResumeError) as exc:
            outcome = _Outcome("blocked", str(exc))
        except (OSError, ValueError, sqlite3.Error) as exc:
            logger.warning("Ошибка контрольной точки: %s", exc)
            outcome = _Outcome("blocked", "Не удалось безопасно сохранить контрольную точку.")
        succeeded = outcome.status == "succeeded"
        if succeeded and self.checkpoint_store is not None and context.checkpoint_id is not None:
            try:
                self.checkpoint_store.complete(context.checkpoint_id)
            except (OSError, ValueError, sqlite3.Error) as exc:
                logger.warning("Не удалось завершить контрольную точку: %s", exc)
        self._save_episode_safe(
            clean_goal, context.steps, outcome.summary, succeeded, context.app_context
        )
        result = ReActRunResult(
            summary=outcome.summary,
            success=succeeded,
            steps=context.steps,
            steps_executed=len(context.steps),
            aborted=outcome.status == "cancelled",
            duration_ms=round((time.perf_counter() - started) * 1000, 2),
            status=outcome.status,
            evidence=outcome.evidence,
            checkpoint_id=context.checkpoint_id,
        )
        self.last_result = result
        return result
