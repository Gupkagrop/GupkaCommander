"""Проверки наблюдаемого результата команд Windows и границ безопасности."""

from unittest.mock import patch

import pytest

from core.agent.goal_verification import driver_status, find_app_window, verify_app_window
from core.agent.tool_registry import ToolRegistry
from core.failsafe import FailSafeMonitor
from core.os_controller import OSController


class Windows:
    def __init__(self, rows):
        self.rows = rows

    def list_windows(self):
        return self.rows


def test_window_identity_uses_process_not_title():
    windows = Windows([(10, "Блокнот"), (20, "Документ")])
    with patch(
        "core.agent.goal_verification._process_image_name", side_effect=["other.exe", "notepad.exe"]
    ):
        assert find_app_window(windows, "notepad.exe") == (20, "Документ")


def test_unknown_process_has_no_window():
    windows = Windows([(10, "Блокнот")])
    with patch("core.agent.goal_verification._process_image_name", return_value="other.exe"):
        assert find_app_window(windows, "notepad.exe") is None


def test_process_matching_ignores_path_and_case():
    windows = Windows([(10, "Документ")])
    with patch("core.agent.goal_verification._process_image_name", return_value="notepad.exe"):
        assert find_app_window(windows, r"C:\Windows\NOTEPAD.EXE") == (10, "Документ")


def test_non_executable_is_not_window_evidence():
    assert find_app_window(Windows([(10, "Документ")]), "notepad") is None


def test_window_confirmation_requires_process():
    with patch("core.agent.goal_verification._process_image_name", return_value="notepad.exe"):
        evidence = verify_app_window(
            Windows([(10, "Документ")]), "notepad.exe", FailSafeMonitor(), 0
        )
    assert evidence is not None and evidence.kind == "window" and evidence.detail == "Документ"


def test_window_confirmation_fails_when_process_absent():
    with patch("core.agent.goal_verification._process_image_name", return_value="other.exe"):
        assert (
            verify_app_window(Windows([(10, "Документ")]), "notepad.exe", FailSafeMonitor(), 0)
            is None
        )


def test_window_wait_respects_cancel():
    monitor = FailSafeMonitor()
    monitor.trigger_abort("test")
    with pytest.raises(InterruptedError):
        verify_app_window(Windows([]), "notepad.exe", monitor, 1)


def test_driver_installed_version_is_reported():
    status = driver_status(["Обновлено", "Установлено - Драйвер 621.40", "Переустановить"])
    assert status and "актуальный" in status.detail and "621.40" in status.detail


def test_driver_update_is_reported():
    status = driver_status(["Драйверы", "Доступно обновление"])
    assert status and "Доступно обновление" in status.detail


def test_driver_tab_alone_does_not_confirm_update():
    assert driver_status(["Драйверы", "Обновлено"]) is None


def test_english_driver_status_is_reported():
    status = driver_status(["Your driver is up to date"])
    assert status and "актуальный" in status.detail


def test_unknown_tool_cannot_execute():
    result = ToolRegistry(failsafe_monitor=FailSafeMonitor()).execute("unknown_tool")
    assert not result.success and result.error == "unknown_tool"


def test_system_window_close_is_blocked():
    result = ToolRegistry(failsafe_monitor=FailSafeMonitor()).execute(
        "window_control", {"action": "close", "target_window": "explorer"}
    )
    assert not result.success and result.error == "safety_gate_blocked"


def test_destructive_command_never_reaches_shell(monkeypatch):
    controller = OSController()
    invoked = []
    monkeypatch.setattr(controller.shell, "run_command", lambda *args: invoked.append(args))
    result = ToolRegistry(os_controller=controller, failsafe_monitor=FailSafeMonitor()).execute(
        "run_command", {"command": r"Remove-Item C:\ -Recurse -Force"}
    )
    assert not result.success and result.error == "safety_gate_blocked" and not invoked
