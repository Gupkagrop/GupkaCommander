"""Проверки публичного цикла агента на управляемых окнах и ответах серверов."""

from __future__ import annotations

import json
import os
from collections.abc import Callable, Iterator
from pathlib import Path
from unittest.mock import patch

import pytest
import requests
import win32gui

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication, QLineEdit

from core.agent.checkpoint_store import CheckpointStore
from core.agent.react_loop import ReActEngine
from core.agent.tool_registry import ToolRegistry
from core.brain.llm_client import LocalLLMClient
from core.failsafe import FailSafeMonitor

Action = tuple[str, dict[str, object]]
GOAL = "Заполни имя и город, затем прочитай город"


def write(field: str, text: str) -> Action:
    return "type_into_ui_element", {"element_name": field, "text": text}


def finish(value: str) -> Action:
    return "finish_task", {"success": True, "evidence": value}


class Planner(requests.Session):
    """Транспорт сервера с зафиксированной последовательностью ответов Chat Completions."""

    def __init__(self, replies: tuple[Action | int, ...]) -> None:
        super().__init__()
        self.replies = iter(replies)
        self.on_request: Callable[[], None] = lambda: None
        self.prompts: list[str] = []

    def post(self, url: str, **kwargs: object) -> requests.Response:
        self.on_request()
        self.prompts.append(json.dumps(kwargs["json"], ensure_ascii=False))
        reply = next(self.replies, 503)
        response = requests.Response()
        if isinstance(reply, int):
            response.status_code = reply
            return response
        name, params = reply
        call = {"function": {"name": name, "arguments": json.dumps(params)}}
        response.status_code = 200
        response._content = json.dumps({"choices": [{"message": {"tool_calls": [call]}}]}).encode()
        return response


class Form:
    """Адаптер границы UI Automation. Текст и курсор принадлежат реальным полям Qt."""

    def __init__(self, root: Path) -> None:
        self.path = root / "tasks.db"
        self.fields = {"Имя": QLineEdit(), "Город": QLineEdit()}
        self.foreground = 17
        self.stop = FailSafeMonitor()
        self.server = Planner(())
        self.hidden: set[str] = set()

    def inspect_window_elements(self, **kwargs: object) -> list[dict[str, object]]:
        return [
            {
                "name": key,
                "control_type": "EditControl",
                "value": field.text(),
                "is_offscreen": key in self.hidden,
            }
            for key, field in self.fields.items()
        ]

    def get_active_window_rect(self) -> tuple[int, int, int, int]:
        return 0, 0, 480, 320

    def read_element_value(self, name: str, **kwargs: object) -> str | None:
        return self.fields[name].text() if name in self.fields else None

    def type_into_element(self, name: str, text: str, **kwargs: object) -> bool:
        if name not in self.fields:
            return False
        self.fields[name].insert(text)
        return True

    def engine(self, *replies: Action | int, steps: int = 6) -> ReActEngine:
        self.server = Planner(replies)
        client = LocalLLMClient(dialect="ollama", model_name="example", session=self.server)
        registry = ToolRegistry(uia_manager=self, failsafe_monitor=self.stop)
        return ReActEngine(
            client,
            registry,
            max_steps=steps,
            budget_seconds=5,
            checkpoint_store=CheckpointStore(self.path),
        )


@pytest.fixture
def form(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Form]:
    monkeypatch.setenv("GUPKA_DATA_DIR", str(tmp_path))
    app = QApplication.instance() or QApplication([])
    window = Form(tmp_path)
    with (
        patch.object(win32gui, "GetForegroundWindow", lambda: window.foreground),
        patch.object(win32gui, "GetClassName", lambda hwnd: "QtWindow"),
        patch.object(win32gui, "GetWindowText", lambda hwnd: "Форма"),
    ):
        yield window
    for field in window.fields.values():
        field.close()
    app.processEvents()


def test_restart_and_repeated_model_plan_insert_each_value_once(form: Form) -> None:
    name = write("Имя", "Анна")
    city = write("Город", "Казань")
    interrupted = form.engine(name, 500).run_task(GOAL)
    assert interrupted.status == "blocked" and interrupted.checkpoint_id
    assert form.fields["Имя"].text() == "Анна"
    assert form.fields["Город"].text() == ""

    restarted = form.engine(name, city, ("inspect_ui_elements", {}), city, finish("Казань"))
    result = restarted.run_task(GOAL, resume_id=interrupted.checkpoint_id, resume_confirmed=True)
    assert form.fields["Имя"].text() == "Анна"
    assert form.fields["Город"].text() == "Казань"
    assert result.status == "succeeded" and result.evidence and result.evidence.detail == "Казань"
    assert CheckpointStore(form.path).latest_unfinished() is None


def test_planner_claim_without_visible_evidence_cannot_succeed(form: Form) -> None:
    result = form.engine(finish("Все реквизиты сохранены"), steps=1).run_task(GOAL)
    assert result.status == "blocked" and result.evidence is None
    assert all(not field.text() for field in form.fields.values())


def test_independent_observation_confirms_visible_value(form: Form) -> None:
    form.fields["Город"].setText("Томск")
    result = form.engine(finish("Томск")).run_task("Прочитай город")
    assert result.status == "succeeded"
    assert result.evidence and result.evidence.kind == "uia" and result.evidence.detail == "Томск"


def test_hidden_value_cannot_confirm_goal(form: Form) -> None:
    form.fields["Город"].setText("Томск")
    form.hidden.add("Город")
    result = form.engine(finish("Томск"), steps=1).run_task("Прочитай город")
    assert result.status == "blocked" and result.evidence is None


def test_planner_can_request_a_missing_choice_without_writing(form: Form) -> None:
    action = ("finish_task", {"needs_input": True, "summary": "Какой город указать?"})
    result = form.engine(action).run_task(GOAL)
    assert result.status == "needs_input"
    assert result.summary == "Какой город указать?"
    assert form.fields["Город"].text() == ""


def test_progress_without_result_leaves_resumable_checkpoint(form: Form) -> None:
    result = form.engine(write("Имя", "Анна"), 503).run_task(GOAL)
    checkpoint = CheckpointStore(form.path).latest_unfinished()
    assert result.status == "blocked" and result.evidence is None
    assert checkpoint and checkpoint.state == "ready" and checkpoint.run_id == result.checkpoint_id
    assert form.fields["Имя"].text() == "Анна" and form.fields["Город"].text() == ""


def test_focus_change_after_observation_prevents_text_entry(form: Form) -> None:
    engine = form.engine(write("Имя", "Анна"), steps=1)

    def switch_window() -> None:
        form.foreground = 18

    form.server.on_request = switch_window
    result = engine.run_task(GOAL)
    assert result.status == "blocked"
    assert form.fields["Имя"].text() == ""


def test_focus_change_rejects_stale_finish_evidence(form: Form) -> None:
    form.fields["Город"].setText("Томск")
    engine = form.engine(finish("Томск"), steps=1)

    def switch_window() -> None:
        form.foreground = 18

    form.server.on_request = switch_window
    result = engine.run_task("Прочитай город")
    assert result.status == "blocked" and result.evidence is None


def test_cancel_before_planning_keeps_form_and_provider_untouched(form: Form) -> None:
    engine = form.engine(write("Имя", "Анна"))
    form.stop.trigger_abort("Esc")
    result = engine.run_task(GOAL)
    assert result.status == "cancelled"
    assert form.server.prompts == []
    assert form.fields["Имя"].text() == ""


def test_cancel_during_planning_discards_late_write(form: Form) -> None:
    engine = form.engine(write("Имя", "Анна"))
    form.server.on_request = lambda: form.stop.trigger_abort("Esc")
    result = engine.run_task(GOAL)
    assert result.status == "cancelled"
    assert len(form.server.prompts) == 1
    assert form.fields["Имя"].text() == ""


def test_missing_target_leaves_uncertain_checkpoint_without_writing_elsewhere(form: Form) -> None:
    action = write("Исчезнувшее поле", "Казань")
    result = form.engine(action, write("Город", "Казань"), finish("Казань")).run_task(GOAL)
    assert result.status == "blocked" and result.evidence is None
    checkpoint = CheckpointStore(form.path).latest_unfinished()
    assert checkpoint and checkpoint.state == "pending"
    assert form.fields["Город"].text() == "" and form.fields["Имя"].text() == ""


def test_readback_distinguishes_two_fields_receiving_same_value(form: Form) -> None:
    first = write("Имя", "Образец")
    second = write("Город", "Образец")
    result = form.engine(first, second, finish("Образец")).run_task(GOAL)
    assert result.status == "succeeded"
    assert {name: field.text() for name, field in form.fields.items()} == {
        "Имя": "Образец",
        "Город": "Образец",
    }


def test_resume_cannot_apply_remaining_steps_to_another_window(form: Form) -> None:
    interrupted = form.engine(write("Имя", "Анна"), 500).run_task(GOAL)
    assert interrupted.checkpoint_id
    form.foreground = 18
    restarted = form.engine(write("Город", "Казань"))
    result = restarted.run_task(GOAL, resume_id=interrupted.checkpoint_id, resume_confirmed=True)
    assert result.status == "blocked" and "окно" in result.summary.lower()
    assert form.fields["Город"].text() == ""
    assert form.server.prompts == []


def test_restart_requires_new_progress_before_reporting_old_value_as_success(form: Form) -> None:
    interrupted = form.engine(write("Имя", "Анна"), 500).run_task(GOAL)
    assert interrupted.checkpoint_id
    restarted = form.engine(finish("Анна"), steps=1)
    result = restarted.run_task(GOAL, resume_id=interrupted.checkpoint_id, resume_confirmed=True)
    assert result.status == "blocked" and result.evidence is None
    assert form.fields["Город"].text() == ""


def test_clearly_failed_completion_remains_blocked_even_with_visible_text(form: Form) -> None:
    form.fields["Город"].setText("Томск")
    action = ("finish_task", {"success": False, "evidence": "Томск", "summary": "Запись отклонена"})
    result = form.engine(action, steps=1).run_task(GOAL)
    assert result.status == "blocked" and result.summary == "Запись отклонена"
    assert result.evidence is None


def test_blank_goal_creates_no_checkpoint_or_provider_request(form: Form) -> None:
    result = form.engine(write("Город", "Казань")).run_task("  ")
    assert result.status == "failed"
    assert form.server.prompts == []
    assert CheckpointStore(form.path).latest_unfinished() is None
