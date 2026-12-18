"""Регрессии подтверждения результата по данным интерфейса Windows."""

import time
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from core.agent.checkpoint_store import CheckpointStore
from core.agent.goal_verification import GoalEvidence, driver_status, find_app_window
from core.agent.react_loop import ReActEngine, _Observation, _RunContext
from core.agent.scenario_store import ScenarioStore
from core.agent.step_verifier import StateSnapshot, VerificationResult
from core.agent.tool_registry import ToolExecutionResult, ToolRegistry
from core.brain.llm_client import LocalLLMClient, PlannerUnavailableError, RejectedPlanError
from core.vision.monitor_manager import MonitorInfo
from core.vision.screen_capture import ScreenFrame


def test_explorer_requires_a_file_window() -> None:
    os_controller = MagicMock()
    os_controller.list_windows.return_value = [
        (11, "Program Manager"), (33, "Control Panel"), (22, "Documents")
    ]
    with (
        patch("core.agent.goal_verification._control_panel_windows", return_value={33}),
        patch("core.agent.goal_verification._process_image_name", return_value="explorer.exe"),
        patch(
            "core.agent.goal_verification.win32gui.GetClassName",
            side_effect=["Progman", "CabinetWClass"],
        ),
    ):
        assert find_app_window(os_controller, "explorer.exe") == (22, "Documents")


def test_control_panel_requires_its_shell_namespace() -> None:
    os_controller = MagicMock()
    os_controller.list_windows.return_value = [(11, "Control Panel"), (22, "Панель управления")]
    ordinary, control = MagicMock(), MagicMock()
    ordinary.Document.Folder.Self.Path = r"C:\Control Panel"
    ordinary.HWND = 11
    control.Document.Folder.Self.Path = "::{26EE0668-A00A-44D7-9371-BEB064C98683}"
    control.HWND = 22
    with patch("core.agent.goal_verification.win32com.client.Dispatch") as dispatch:
        dispatch.return_value.Windows.return_value = [ordinary, control]
        assert find_app_window(os_controller, "control.exe") == (22, "Панель управления")


def test_uwp_window_requires_matching_hosted_process() -> None:
    controller = MagicMock()
    controller.list_windows.return_value = [(11, "Калькулятор"), (22, "Calculator")]
    owners = {11: "applicationframehost.exe", 22: "applicationframehost.exe",
              12: "other.exe", 23: "calculatorapp.exe"}

    def enumerate_children(hwnd: int, callback: MagicMock, arg: object) -> None:
        callback(hwnd + 1, arg)

    with (
        patch("core.agent.goal_verification._process_image_name", side_effect=owners.__getitem__),
        patch("core.agent.goal_verification.win32gui.EnumChildWindows", enumerate_children),
    ):
        assert find_app_window(controller, "CalculatorApp.exe") == (22, "Calculator")


def test_current_driver_from_russian_nvidia_app() -> None:
    installed = "Установлено - Драйвер GeForce Game Ready Версия: 621.40"
    labels = ["Драйверы", "Обновлено", installed, "Переустановить"]
    result = driver_status(labels)
    assert result is not None
    assert result.kind == "driver"
    assert "621.40" in result.detail
    assert driver_status(["Обновлено", "Драйверы"]) is None


def test_driver_tab_with_notification_uses_exact_accessible_name() -> None:
    tab = "Драйверы, has notification"
    uia = MagicMock()
    uia.inspect_window_elements.side_effect = [
        [
            {"name": "Драйверы", "control_type": "TextControl"},
            {"name": "Драйверы", "control_type": "ButtonControl", "is_offscreen": True},
            {"name": tab, "control_type": "ButtonControl"},
        ],
        [{"name": "Доступно обновление"}],
    ]
    failsafe = MagicMock()
    failsafe.is_interrupted.return_value = False
    engine = ReActEngine(MagicMock(), MagicMock(), uia_manager=uia, failsafe_monitor=failsafe)
    outcome = engine._read_driver_window(42, _RunContext(time.monotonic() + 5, 2))
    assert outcome.status == "succeeded"
    assert outcome.evidence is not None
    uia.click_exact_element.assert_called_once_with(42, tab, control_type="button")


def test_visual_finish_requires_matching_line_from_separate_read() -> None:
    client = MagicMock()
    failsafe = MagicMock()
    failsafe.is_interrupted.return_value = False
    engine = ReActEngine(client, MagicMock(), failsafe_monitor=failsafe)
    region = MonitorInfo(1, 0, 0, 100, 100)
    obs = _Observation(region, "", "", image_b64="frame", image_region=region)
    context = _RunContext(time.monotonic() + 5, 2)
    params = {"success": True, "evidence": "Selected: Teal"}

    client.transcribe_visible_text.return_value = "Not selected: Teal"
    assert engine._finish(params, obs, context) is None
    client.transcribe_visible_text.return_value = "Options\nSelected: Teal"
    result = engine._finish(params, obs, context)
    assert result is not None
    assert result.evidence is not None
    assert result.evidence.kind == "vision"


def test_scenario_runs_request_fresh_consent_for_the_current_window(tmp_path: Path) -> None:
    scenario = ScenarioStore(tmp_path / "scenarios.db").save("Документ", "Закрой Документ", [])
    window = (123, 10, 20, "Class", "Документ")
    controller = MagicMock()
    controller.window_for_closing.return_value = window
    confirm = MagicMock(return_value=False)
    failsafe = MagicMock()
    failsafe.is_interrupted.return_value = False
    registry = ToolRegistry(
        os_controller=controller, failsafe_monitor=failsafe, consent_confirm=confirm
    )
    verifier = MagicMock()
    verifier.foreground_id.return_value = window[0]
    verifier.verify_step.return_value = VerificationResult(False, False, False)
    engine = ReActEngine(
        MagicMock(), registry, step_verifier=verifier, failsafe_monitor=failsafe,
        checkpoint_store=CheckpointStore(tmp_path / "checkpoints.db"),
    )
    obs = _Observation(MonitorInfo(1, 0, 0, 100, 100), "Документ", "", foreground_id=123)
    plan = [
        {"tool": "window_control", "parameters": {"action": "close", "target_window": "Документ"}}
    ]
    with (
        patch.object(engine, "_observe", return_value=obs),
        patch.object(engine, "_snapshot", return_value=StateSnapshot(foreground_id=123)),
        patch.object(engine, "_plan_step_actions", return_value=plan),
    ):
        first = engine.run_task(scenario.goal, scenario_hints=scenario.hints)
        second = engine.run_task(scenario.goal, scenario_hints=scenario.hints)

    assert first.status == second.status == "blocked"
    assert first.checkpoint_id and second.checkpoint_id
    assert first.checkpoint_id != second.checkpoint_id
    assert confirm.call_count == 2
    controller.close_confirmed_window.assert_not_called()


def test_planner_http_error_retains_verified_step(tmp_path: Path) -> None:
    store = CheckpointStore(tmp_path / "checkpoints.db")
    tools = MagicMock()
    tools.execute.return_value = ToolExecutionResult("press_key", True, "Текст выделен.", "UIA")
    verifier = MagicMock()
    verifier.foreground_id.return_value = 123
    verifier.verify_step.return_value = VerificationResult(True, True, True)
    engine = ReActEngine(MagicMock(), tools, step_verifier=verifier, checkpoint_store=store)
    obs = _Observation(MonitorInfo(1, 0, 0, 100, 100), "Документ", "", foreground_id=123)
    plan = [{"tool": "press_key", "parameters": {"key": "ctrl+a"}}]
    with (
        patch.object(engine, "_observe", return_value=obs),
        patch.object(engine, "_snapshot", return_value=StateSnapshot(foreground_id=123)),
        patch.object(
            engine, "_plan_step_actions", side_effect=[plan, PlannerUnavailableError("HTTP 500")]
        ),
    ):
        result = engine.run_task("Выдели текст и введи новое значение")
    assert result.status == "blocked" and result.evidence is None
    assert "HTTP 500" in result.summary and "Текст выделен." in result.summary
    tools.execute.assert_called_once()
    checkpoint = store.latest_unfinished()
    assert checkpoint is not None and checkpoint.state == "ready"
    assert [step["tool"] for step in checkpoint.steps] == ["press_key"]


def test_hybrid_vision_requires_current_window_and_never_sends_memory() -> None:
    local = MagicMock()
    local.supports_images = False
    cloud = MagicMock()
    cloud.supports_images = True
    cloud.plan_actions.return_value = [{"tool": "run_command", "parameters": {}}]
    verifier = MagicMock()
    verifier.foreground_id.return_value = 11
    monitor = MagicMock()
    monitor.is_interrupted.return_value = False
    engine = ReActEngine(local, MagicMock(), step_verifier=verifier, failsafe_monitor=monitor,
                         cloud_vision_client=cloud)
    region = MonitorInfo(1, 0, 0, 100, 100)
    obs = _Observation(region, "Текущее окно", "", image_b64="frame", image_region=region,
                       foreground_id=11)
    context = _RunContext(time.monotonic() + 5, 2, steps=[{"output": "Личная запись"}])
    with patch.object(engine, "_window_region", return_value=region), patch.object(
        engine, "_ocr_prompt", return_value=""
    ):
        assert engine._plan_step_actions("Задача", 1, obs, context, "Личная память", None) == []
        request = cloud.plan_actions.call_args.kwargs
        assert "Личная запись" not in request["prompt"]
        assert "Личная память" not in request["system_prompt"]
        assert request["image_b64"] == "frame"
        obs.evidence = (GoalEvidence("dom", "Кнопка"),)
        assert not engine._use_cloud_vision(obs, context)
        obs.evidence = ()
        verifier.foreground_id.return_value = 22
        assert not engine._use_cloud_vision(obs, context)
        verifier.foreground_id.return_value = 11
        context.resume_observation = obs
        assert not engine._use_cloud_vision(obs, context)



def test_hybrid_visual_recovery_uses_cloud_after_empty_local_plan() -> None:
    local = MagicMock()
    local.supports_images = True
    local.plan_actions.return_value = []
    cloud = MagicMock()
    cloud.supports_images = True
    cloud.plan_actions.return_value = [{"tool": "click_screen", "parameters": {"x": 1, "y": 2}}]
    verifier = MagicMock()
    verifier.foreground_id.return_value = 11
    monitor = MagicMock()
    monitor.is_interrupted.return_value = False
    engine = ReActEngine(local, MagicMock(), step_verifier=verifier, failsafe_monitor=monitor,
                         cloud_vision_client=cloud)
    region = MonitorInfo(1, 0, 0, 100, 100)
    obs = _Observation(region, "Окно", "", image_b64="frame", image_region=region,
                       foreground_id=11)
    context = _RunContext(time.monotonic() + 5, 2, steps=[{"output": "Личная запись"}])
    with patch.object(engine, "_window_region", return_value=region), patch.object(
        engine, "_ocr_prompt", return_value=""
    ):
        result = engine._plan_step_actions("Задача", 1, obs, context, "Личная память", None)
        assert result == [{"tool": "click_screen", "parameters": {"x": 1, "y": 2}}]
        request = cloud.plan_actions.call_args.kwargs
        assert "Личная запись" not in request["prompt"]
        assert "Личная память" not in request["system_prompt"]
        cloud.reset_mock()
        verifier.foreground_id.return_value = 22
        assert engine._plan_step_actions("Задача", 1, obs, context, "Личная память", None) == []
        cloud.plan_actions.assert_not_called()



def test_hybrid_escalates_failed_visual_step_with_current_frame() -> None:
    local = MagicMock()
    local.supports_images = True
    cloud = MagicMock()
    cloud.supports_images = True
    cloud.plan_actions.return_value = [{"tool": "inspect_ui_elements", "parameters": {}}]
    verifier = MagicMock()
    verifier.foreground_id.return_value = 11
    monitor = MagicMock()
    monitor.is_interrupted.return_value = False
    engine = ReActEngine(local, MagicMock(), step_verifier=verifier, failsafe_monitor=monitor,
                         cloud_vision_client=cloud)
    region = MonitorInfo(1, 0, 0, 100, 100)
    obs = _Observation(region, "Окно", "", image_b64="frame", image_region=region,
                       foreground_id=11)
    context = _RunContext(time.monotonic() + 5, 2, escalated=True)
    with patch.object(engine, "_window_region", return_value=region), patch.object(
        engine, "_ocr_prompt", return_value=""
    ):
        assert engine._plan_step_actions("Задача", 2, obs, context, "", None)
        cloud.plan_actions.assert_called_once()
        local.plan_actions.assert_not_called()
        verifier.foreground_id.return_value = 22
        assert not engine._use_cloud_vision(obs, context)

def test_text_readback_is_exposed_once_and_only_in_the_same_window() -> None:
    engine = ReActEngine(MagicMock(), MagicMock(), step_verifier=MagicMock())
    region = MonitorInfo(1, 0, 0, 100, 100)
    evidence = GoalEvidence("uia", "Контрольный результат")
    for window in (11, 22):
        observations = [_Observation(region, "", "", foreground_id=window) for _ in range(2)]
        context = _RunContext(time.monotonic() + 5, 2, text_readback=(11, evidence))
        with (
            patch.object(engine, "_observe", side_effect=observations),
            patch.object(engine, "_check_budget"),
            patch.object(engine, "_plan_step_actions", return_value=[{}]),
            patch.object(engine, "_execute_batch", return_value=None),
        ):
            engine._run_steps("Замени текст", context, None)
        assert (evidence in observations[0].evidence) == (window == 11)
        assert evidence not in observations[1].evidence
        assert context.text_readback is None


def test_resume_cannot_finish_on_the_saved_intermediate_state() -> None:
    client = MagicMock()
    engine = ReActEngine(client, MagicMock())
    region = MonitorInfo(1, 0, 0, 100, 100)
    obs = _Observation(region, "", "", image_b64="frame", image_region=region)
    context = _RunContext(
        time.monotonic() + 5,
        2,
        steps=[{"tool": "click_screen"}, {"tool": "inspect_ui_elements", "success": True}],
        resumed_steps=1,
    )
    assert engine._finish({"success": True, "evidence": "Selected: Teal"}, obs, context) is None
    assert "оставшуюся часть цели" in context.hint
    client.transcribe_visible_text.assert_not_called()


def test_resume_blocks_when_unverified_click_leaves_the_previous_result() -> None:
    client = MagicMock()
    client.transcribe_visible_text.return_value = "SELECTED: TEAL"
    monitor = MagicMock()
    monitor.is_interrupted.return_value = False
    engine = ReActEngine(client, MagicMock(), failsafe_monitor=monitor)
    region = MonitorInfo(1, 0, 0, 100, 100)
    obs = _Observation(region, "", "", image_b64="frame", image_region=region)
    context = _RunContext(
        time.monotonic() + 5,
        2,
        steps=[{"tool": "click_screen"}, {"tool": "click_screen", "success": True}],
        resumed_steps=1,
        resume_observation=obs,
        awaiting_visual_confirmation=True,
    )
    result = engine._finish({"success": True, "evidence": "SELECTED: TEAL"}, obs, context)
    assert result is not None and result.status == "blocked"
    assert context.awaiting_visual_confirmation


def test_coordinate_click_requires_an_available_frame() -> None:
    engine = ReActEngine(MagicMock(), MagicMock())
    obs = _Observation(MonitorInfo(1, 0, 0, 100, 100), "", "")
    assert not engine._can_act("click_screen", {}, obs, _RunContext(time.monotonic() + 5, 2), 0)


def test_confirmed_uia_input_is_not_replayed_after_a_read_only_step() -> None:
    verifier = MagicMock()
    verifier.foreground_id.return_value = 11
    engine = ReActEngine(MagicMock(), MagicMock(), step_verifier=verifier)
    obs = _Observation(MonitorInfo(1, 0, 0, 100, 100), "", "", foreground_id=11)
    params = {"element_name": "Название", "text": "Результат"}
    tool = "type_into_ui_element"
    previous = {
        "tool": tool, "params": params, "foreground_after": 11,
        "verified_input": True, "success": True,
    }
    context = _RunContext(
        time.monotonic() + 5, 2, steps=[previous, {"tool": "inspect_ui_elements"}]
    )

    assert not engine._can_act(tool, params, obs, context, 0)
    assert "уже подтверждён" in context.hint
    assert engine._can_act(tool, {**params, "element_name": "Описание"}, obs, context, 0)
    verifier.foreground_id.return_value = obs.foreground_id = 22
    assert engine._can_act(tool, params, obs, context, 0)


def test_visual_task_stops_before_observing_a_different_window() -> None:
    verifier = MagicMock()
    verifier.foreground_id.return_value = 22
    engine = ReActEngine(MagicMock(), MagicMock(), step_verifier=verifier)
    context = _RunContext(time.monotonic() + 5, 2, visual_focus=11)
    with patch.object(engine, "_observe") as observe:
        outcome = engine._run_steps("Нажми кнопку на холсте", context, None)
    assert outcome.status == "blocked"
    observe.assert_not_called()


def test_named_task_blocks_before_planning_when_other_window_is_active() -> None:
    tools = MagicMock()
    tools.os_controller.list_windows.return_value = [(11, "Калькулятор"), (22, "Блокнот")]
    verifier = MagicMock()
    verifier.foreground_id.return_value = 22
    engine = ReActEngine(MagicMock(), tools, step_verifier=verifier)
    with patch.object(engine, "_observe") as observe:
        outcome = engine._run_steps(
            "В окне «Калькулятор», нажми 7, затем нажми Плюс",
            _RunContext(time.monotonic() + 5, 2),
            None,
        )
    assert outcome.status == "blocked"
    assert "Калькулятор" in outcome.summary
    tools.os_controller.focus_window_handle.assert_called_once_with(11)
    observe.assert_not_called()


def test_named_task_checks_focus_after_activation_request() -> None:
    tools = MagicMock()
    verifier = MagicMock()
    verifier.foreground_id.side_effect = [22, 11]
    engine = ReActEngine(MagicMock(), tools, step_verifier=verifier)
    assert engine._activate_named_window(11, _RunContext(time.monotonic() + 5, 2))
    tools.os_controller.focus_window_handle.assert_called_once_with(11)


def test_uia_prompt_contains_relevant_button_beyond_first_forty_items() -> None:
    items = [
        {"name": f"Параметр {index}", "control_type_id": 50000} for index in range(10, 55)
    ]
    target = {"name": "Семь", "automation_id": "num7Button", "control_type_id": 50000}
    display = {"name": "Отображать как 0", "control_type": "TextControl"}
    chosen = ReActEngine._prioritize_uia([*items, target, display], "Нажми 7 и прочитай дисплей")
    assert chosen[0] == target
    assert display in chosen
    assert len(chosen) <= 40


def test_ordered_buttons_switch_to_readout_and_prevent_an_extra_click() -> None:
    client, tools, verifier = MagicMock(), MagicMock(), MagicMock()
    engine = ReActEngine(client, tools, step_verifier=verifier)
    body = "Последовательно нажми кнопки 7, плюс, 5 и равно. Прочитай итог"
    count = engine._ordered_button_count(body)
    assert count == 4
    steps = [{"tool": "click_ui_element", "success": True} for _ in range(3)]
    context = _RunContext(time.monotonic() + 5, 6, steps=steps, expected_clicks=count)
    region = MonitorInfo(1, 0, 0, 100, 100)
    obs = _Observation(region, "", "")
    assert engine._finish({"success": True}, obs, context) is None
    steps.append({"tool": "click_ui_element", "success": True})
    assert "click_ui_element" in engine._unavailable_tools("", obs, context)
    assert "finish_task" not in engine._unavailable_tools("", obs, context)
    engine._execute_batch(5, [{"tool": "click_ui_element"}], obs, context, None)
    tools.execute.assert_not_called()


def test_finish_accepts_only_an_actual_rendered_uia_row() -> None:
    row = 'TextControl "12" @ (551, 293) ID=NormalOutput'
    obs = _Observation(MonitorInfo(1, 0, 0, 100, 100), "", "", uia_rows=(f"[33] {row}",))
    assert ReActEngine._find_finish_evidence(row, obs) == GoalEvidence("uia", row)
    assert ReActEngine._find_finish_evidence(row.replace('"12"', '"13"'), obs) is None


def test_named_task_cannot_send_a_click_to_another_named_window() -> None:
    verifier = MagicMock()
    verifier.foreground_id.return_value = 11
    engine = ReActEngine(MagicMock(), MagicMock(), step_verifier=verifier)
    region = MonitorInfo(1, 0, 0, 100, 100)
    obs = _Observation(region, "", "", foreground_id=11)
    context = _RunContext(time.monotonic() + 5, 2, named_window_title="Калькулятор")
    assert not engine._can_act("click_ui_element", {"window_title": "Блокнот"}, obs, context, 0)
    assert engine._can_act("click_ui_element", {"window_title": "калькулятор"}, obs, context, 0)


def test_visual_click_checks_the_top_window_at_the_target_point() -> None:
    engine = ReActEngine(MagicMock(), MagicMock())
    with (
        patch("core.agent.react_loop.win32gui.GetForegroundWindow", return_value=11),
        patch("core.agent.react_loop.win32gui.WindowFromPoint", return_value=33) as hit,
        patch("core.agent.react_loop.win32gui.GetAncestor", side_effect=[11, 22]),
    ):
        params = {"x": 100, "y": 120}
        assert engine._visual_point_in_window("click_screen", params, 11)
        assert not engine._visual_point_in_window("click_screen", params, 11)
        hit.assert_called_with((100, 120))


def test_window_crop_preserves_click_coordinates_on_secondary_monitor() -> None:
    frame = ScreenFrame(4, 4, bytes(range(48)), monitor_index=2, left=-4, top=0)
    region = MonitorInfo(index=2, left=-3, top=1, width=2, height=2)
    cropped = frame.crop(region)
    assert cropped.rect == (-3, 1, 2, 2)
    assert cropped.rgb == bytes([15, 16, 17, 18, 19, 20, 27, 28, 29, 30, 31, 32])
    assert ReActEngine._resolve_screen_click({"x": 1000, "y": 1000}, region) == {
        "x": -2,
        "y": 2,
        "normalized": False,
        "monitor_index": 2,
    }


def test_frame_pixel_coordinates_are_offset_and_reject_out_of_bounds() -> None:
    region = MonitorInfo(2, -1100, 480, 720, 440)
    assert ReActEngine._resolve_screen_click({"x": 510, "y": 175, "normalized": False}, region) == {
        "x": -590,
        "y": 655,
        "normalized": False,
        "monitor_index": 2,
    }
    outside = {"x": 720, "y": 5, "normalized": False}
    assert ReActEngine._resolve_screen_click(outside, region) is None
    assert ReActEngine._resolve_screen_click({"x": 1001, "y": 5}, region) is None
    assert ReActEngine._resolve_screen_click({"x": 5}, region) is None


@pytest.mark.parametrize("reason", ["tree", "failures", "long"])
def test_hybrid_complex_text_routing_and_local_fallback(reason: str) -> None:
    local = MagicMock()
    local.plan_actions.return_value = [{"tool": "inspect_ui_elements", "parameters": {}}]
    cloud = MagicMock()
    cloud.plan_actions.return_value = [{"tool": "inspect_ui_elements", "parameters": {}}]
    verifier = MagicMock()
    verifier.foreground_id.return_value = 11
    monitor = MagicMock()
    monitor.is_interrupted.return_value = False
    engine = ReActEngine(local, MagicMock(), step_verifier=verifier, failsafe_monitor=monitor,
                         cloud_text_client=cloud)
    region = MonitorInfo(1, 0, 0, 100, 100)
    obs = _Observation(region, "Окно", "", image_b64="private image", foreground_id=11)
    if reason == "tree":
        obs.uia_elements = [{} for _ in range(20)]
    failures = [{"success": False, "output": "private history"}]
    failures *= 2 if reason == "failures" else 0
    context = _RunContext(time.monotonic() + 5, 10, steps=failures)
    step = 6 if reason == "long" else 1
    assert engine._plan_step_actions("Задача", step, obs, context, "private memory", None)
    request = cloud.plan_actions.call_args.kwargs
    assert request["image_b64"] is None
    assert "private history" not in request["prompt"]
    assert "private memory" not in request["system_prompt"]
    cloud.plan_actions.side_effect = PlannerUnavailableError("offline")
    assert engine._plan_step_actions("Задача", step, obs, context, "private memory", None)
    assert local.plan_actions.call_args.kwargs["system_prompt"] == "private memory"


def test_hybrid_rejected_cloud_tool_does_not_retry_locally() -> None:
    local = MagicMock()
    cloud = LocalLLMClient(dialect="openrouter", api_key="fixture")
    verifier = MagicMock()
    verifier.foreground_id.return_value = 11
    monitor = MagicMock()
    monitor.is_interrupted.return_value = False
    engine = ReActEngine(local, MagicMock(), step_verifier=verifier, failsafe_monitor=monitor,
                         cloud_text_client=cloud)
    obs = _Observation(MonitorInfo(1, 0, 0, 100, 100), "Окно", "", foreground_id=11)
    context = _RunContext(time.monotonic() + 5, 10)
    calls = [{"function": {"name": "run_command", "arguments": '{"command":"Get-Date"}'}}]
    payload = {"choices": [{"message": {"tool_calls": calls}}]}
    with patch.object(cloud, "_completion_json", return_value=payload):
        with pytest.raises(RejectedPlanError):
            engine._plan_step_actions("Задача", 6, obs, context, "память", None)
    local.plan_actions.assert_not_called()
