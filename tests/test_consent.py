"""Проверки одноразовых разрешений на действие."""

import time
from concurrent.futures import ThreadPoolExecutor

from core.consent import ConsentTarget, consent_deadline, has_bound_shell_effect, request_consent


def test_consent_is_bound_and_one_use() -> None:
    target = ConsentTarget("delete", "file", "Удаление", (123,))
    grant = request_consent(target, lambda _target, _deadline: True)
    assert grant is not None
    assert grant.consume(target)
    assert not grant.consume(target)


def test_drift_cancel_and_expiry_fail_closed() -> None:
    target = ConsentTarget("delete", "file", "Удаление", (123,))
    other = ConsentTarget("delete", "file", "Удаление", (124,))
    grant = request_consent(target, lambda _target, _deadline: True)
    assert grant is not None and not grant.consume(other)
    assert not grant.consume(target)
    grant = request_consent(target, lambda _target, _deadline: True)
    assert grant is not None and not grant.consume(target, cancelled=True)
    grant = request_consent(target, lambda _target, _deadline: True)
    assert grant is not None
    grant.deadline = time.monotonic() - 1
    assert not grant.consume(target)


def test_rejected_missing_or_late_confirmation() -> None:
    target = ConsentTarget("send", "recipient", "Отправка", (1,))
    assert request_consent(target, None) is None
    assert request_consent(target, lambda _target, _deadline: False) is None
    assert request_consent(target, lambda _target, _deadline: True, timeout=0) is None
    assert request_consent(ConsentTarget("", "", ""), lambda *_: True) is None


def test_consent_respects_the_parent_task_deadline() -> None:
    target = ConsentTarget("send", "recipient", "Отправка", (1,))
    end = time.monotonic() + 1
    with consent_deadline(end):
        grant = request_consent(target, lambda _target, deadline: deadline == end)
    assert grant is not None
    assert grant.deadline == end
    with consent_deadline(time.monotonic() - 1):
        assert request_consent(target, lambda *_: True) is None


def test_shell_accepts_read_only_commands_without_output_redirection() -> None:
    assert has_bound_shell_effect("Get-Process")
    assert has_bound_shell_effect("Get-Content 'test.txt'")
    assert not has_bound_shell_effect("Get-Process > test.txt")
    assert not has_bound_shell_effect("Set-Content test.txt draft")


def test_concurrent_consumption_only_once() -> None:
    target = ConsentTarget("send", "recipient", "Отправка", (1,))
    grant = request_consent(target, lambda _target, _deadline: True)
    assert grant is not None
    with ThreadPoolExecutor(max_workers=8) as executor:
        results = list(executor.map(lambda _: grant.consume(target), range(32)))
    assert sum(results) == 1


def test_action_classifier_uses_the_clicked_element_only() -> None:
    from core.consent import unbound_effect

    assert unbound_effect("click_ui_element", {"element_name": "Очистить журнал"}, "")
    assert unbound_effect(
        "browser_click", {"index": 2}, "[1]<button>Открыть</button>\n[2]<button>Отправить</button>"
    )
    assert not unbound_effect(
        "browser_click", {"index": 1}, "[1]<button>Открыть</button>\n[2]<button>Отправить</button>"
    )
    assert not unbound_effect("click_ui_element", {"element_name": "Открыть"}, "Удалить")


def test_registry_close_requires_matching_window_and_preserves_hard_denial() -> None:
    from unittest.mock import MagicMock

    from core.agent.tool_registry import ToolRegistry

    controller = MagicMock()
    monitor = MagicMock()
    monitor.is_aborted.return_value = False
    state = (123, 10, 20, "Class", "Документ")
    controller.window_for_closing.return_value = state
    controller.close_confirmed_window.return_value = True
    registry = ToolRegistry(
        os_controller=controller,
        failsafe_monitor=monitor,
        consent_confirm=lambda _target, _deadline: True,
        confirm_callback=lambda *_: True,
    )
    result = registry.execute("window_control", {"action": "close", "target_window": "Документ"})
    assert result.success
    controller.close_confirmed_window.assert_called_once_with(state)
    controller.close_confirmed_window.reset_mock()
    controller.window_for_closing.side_effect = [state, (124, 10, 20, "Class", "Документ")]
    result = registry.execute("window_control", {"action": "close", "target_window": "Документ"})
    assert result.error == "safety_gate_blocked"
    controller.close_confirmed_window.assert_not_called()
    result = registry.execute("window_control", {"action": "close", "target_window": "explorer"})
    assert result.error == "safety_gate_blocked"
