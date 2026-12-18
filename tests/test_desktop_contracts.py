import os
import time
from concurrent.futures import ThreadPoolExecutor

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtWidgets import QApplication, QFileDialog, QLabel

from core.agent.task_pause import TaskPause
from core.brain.local_http import check_request
from core.brain.model_settings import parse_local_model_settings
from core.consent import ConsentTarget, request_consent
from core.failsafe import FailSafeMonitor, safe_execution
from gui.spotlight_bar import SpotlightBar
from gui.visible_latency import FirstVisibleResponse


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def bar(app):
    widget = SpotlightBar(hide_on_focus_loss=True)
    yield widget
    widget.close()
    app.processEvents()


def test_select_file_shows_removal_control_and_focuses_input(app, bar, monkeypatch, tmp_path):
    path = tmp_path / "report.pdf"
    path.write_bytes(b"PDF")
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *args: (str(path), ""))
    bar.show()
    bar._attachment_button.setFocus()
    app.processEvents()
    bar._choose_attachment()
    app.processEvents()
    assert bar.isVisible() and bar.get_hide_on_focus_loss()
    assert bar.focusWidget() is bar.search_input
    assert bar._attachment_remove.isVisible()
    assert path.name in bar._attachment_button.toolTip()


def test_cancel_file_selection_restores_focus_and_setting(app, bar, monkeypatch):
    def cancel(*args):
        assert not bar.get_hide_on_focus_loss()
        return "", ""

    monkeypatch.setattr(QFileDialog, "getOpenFileName", cancel)
    bar.show()
    bar._attachment_button.setFocus()
    app.processEvents()
    bar._choose_attachment()
    app.processEvents()
    assert bar.isVisible() and bar.get_hide_on_focus_loss()
    assert bar.focusWidget() is bar.search_input


def test_file_selection_submits_question_and_path_once(bar, monkeypatch, tmp_path):
    path = tmp_path / "report.pdf"
    path.write_bytes(b"PDF")
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *args: (str(path), ""))
    sent = []
    plain = []
    bar.attachment_submitted.connect(lambda text, filename: sent.append((text, filename)))
    bar.command_submitted.connect(plain.append)
    bar._choose_attachment()
    bar.set_input_text("Что написано?")
    bar._on_enter_pressed()
    bar._on_enter_pressed()
    assert sent == [("Что написано?", str(path))]
    assert plain == ["Что написано?"]


def test_removing_file_returns_to_plain_command(bar, monkeypatch, tmp_path):
    path = tmp_path / "report.pdf"
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *args: (str(path), ""))
    sent = []
    bar.command_submitted.connect(sent.append)
    bar._choose_attachment()
    bar._clear_attachment()
    bar.set_input_text("Открой окно")
    bar._on_enter_pressed()
    assert sent == ["Открой окно"]
    assert not bar._attachment_remove.isVisible()


def test_empty_input_is_not_dispatched(bar):
    sent = []
    bar.command_submitted.connect(sent.append)
    bar.set_input_text("  ")
    bar._on_enter_pressed()
    assert sent == []


def test_user_input_can_be_corrected_and_cleared(bar):
    bar.set_input_text("открой блокнот")
    assert bar.get_input_text() == "открой блокнот"
    bar.set_input_text("открой калькулятор")
    assert bar.get_input_text() == "открой калькулятор"
    bar.clear_input()
    assert bar.get_input_text() == ""


def test_first_response_is_measured_after_paint_only(app):
    label = QLabel("Ответ")
    seen = []
    monitor = FirstVisibleResponse(label, lambda: seen.append("shown"))
    monitor.watch(label)
    app.processEvents()
    assert seen == []
    label.show()
    for _ in range(5):
        app.processEvents()
    assert seen == ["shown"]
    label.update()
    for _ in range(5):
        app.processEvents()
    assert seen == ["shown"]
    label.close()


def test_pause_revision_changes_on_resume():
    pause = TaskPause()
    assert pause.snapshot() == (False, 0)
    assert pause.toggle()
    assert pause.snapshot() == (True, 1)
    pause.resume()
    assert pause.snapshot() == (False, 2)


def test_pause_retains_selected_target():
    pause = TaskPause()
    target = (11, 12, 13, "Class", "Window")
    pause.capture_target(target)
    pause.toggle()
    pause.resume()
    assert pause.target == target


def test_pre_cancelled_operation_never_enters_action():
    monitor = FailSafeMonitor()
    monitor.trigger_abort("Остановка")
    events = []
    with pytest.raises(InterruptedError):
        with safe_execution(monitor=monitor):
            events.append("clicked")
    assert events == []


def test_cancellation_inside_operation_interrupts_before_next_action():
    monitor = FailSafeMonitor()
    events = []
    with pytest.raises(InterruptedError):
        with safe_execution(monitor=monitor) as guard:
            events.append("first")
            monitor.trigger_abort("Остановка")
            guard.check()
            events.append("second")
    assert events == ["first"]


def test_late_network_response_is_rejected_after_cancel():
    monitor = FailSafeMonitor()
    monitor.trigger_abort("Остановка")
    with pytest.raises(InterruptedError):
        check_request(monitor.is_interrupted, None)


def test_late_network_response_is_rejected_after_deadline():
    with pytest.raises(TimeoutError):
        check_request(lambda: False, time.monotonic() - 1)


def test_reset_allows_new_task_after_cancel():
    monitor = FailSafeMonitor()
    monitor.trigger_abort("Остановка")
    monitor.reset_abort()
    monitor.check_abort()
    assert not monitor.is_aborted()


def test_first_cancel_reason_is_preserved():
    monitor = FailSafeMonitor()
    monitor.trigger_abort("Первая причина")
    monitor.trigger_abort("Вторая причина")
    assert monitor.abort_reason == "Первая причина"


def test_closing_dialog_does_not_quit_background_application(app, monkeypatch, tmp_path):
    from main import GupkaCommanderApp

    monkeypatch.setenv("GUPKA_DATA_DIR", str(tmp_path))
    previous = app.quitOnLastWindowClosed()
    controller = GupkaCommanderApp(
        app=app,
        enable_voice=False,
        enable_hotkey=False,
        enable_tray=False,
        enable_llm_autostart=False,
    )
    try:
        app.setQuitOnLastWindowClosed(True)
        controller.start(start_hidden=True)
        assert not app.quitOnLastWindowClosed()
    finally:
        controller.shutdown()
        app.setQuitOnLastWindowClosed(previous)


def test_openrouter_images_are_disabled_without_permission():
    model = {"source": "openrouter", "openrouter_model": "example/model"}
    assert not parse_local_model_settings({"models": {"llm": model}}).supports_images


def test_concurrent_confirmation_can_only_be_used_once() -> None:
    target = ConsentTarget("Удалить", "образец", "Очистка", (42,))
    grant = request_consent(target, lambda subject, deadline: subject == target)
    assert grant is not None
    with ThreadPoolExecutor(max_workers=8) as pool:
        outcomes = list(pool.map(grant.consume, [target] * 16))
    assert outcomes.count(True) == 1


def test_replacement_target_cannot_reuse_confirmation() -> None:
    original = ConsentTarget("Удалить", "образец", "Очистка", (42,))
    replacement = ConsentTarget("Удалить", "образец", "Очистка", (43,))
    grant = request_consent(original, lambda subject, deadline: True)
    assert grant is not None
    assert not grant.consume(replacement)
    assert not grant.consume(original)


def test_refused_confirmation_creates_no_grant() -> None:
    target = ConsentTarget("Отправить", "тестовое письмо", "Передача данных", (42,))
    assert request_consent(target, lambda subject, deadline: False) is None
