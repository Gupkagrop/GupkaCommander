import threading
import time
from unittest.mock import MagicMock, patch

import pytest

from core.agent.goal_verification import GoalEvidence
from core.agent.react_loop import ReActEngine, _Observation, _RunContext
from core.agent.task_pause import TaskPause
from core.vision.monitor_manager import MonitorInfo


def test_pause_discards_plans_and_cancellation_remains_active() -> None:
    verifier = MagicMock()
    engine = ReActEngine(MagicMock(), MagicMock(), step_verifier=verifier)
    pause = TaskPause()
    context = _RunContext(time.monotonic() + 2, 4, pause_control=pause)
    obs = _Observation(MonitorInfo(1, 0, 0, 100, 100), '', '')
    pause.toggle()
    assert engine._execute_batch(1, [{'tool': 'press_key'}], obs, context, None) is None
    engine.tool_registry.execute.assert_not_called()
    verifier.check_failsafe.side_effect = InterruptedError
    with pytest.raises(InterruptedError):
        engine._wait_for_pause(context, 1, None)


def test_resume_preserves_deadline_and_observation_must_be_replanned() -> None:
    verifier = MagicMock()
    engine = ReActEngine(MagicMock(), MagicMock(), step_verifier=verifier)
    pause = TaskPause()
    context = _RunContext(time.monotonic() + 2, 4, pause_control=pause)
    original = context.deadline
    pause.toggle()
    timer = threading.Timer(0.1, pause.resume)
    timer.start()
    engine._wait_for_pause(context, 1, None)
    timer.join()
    assert context.deadline >= original + 0.08
    assert context.pause_revision == pause.snapshot()[1]
    pause.toggle()
    pause.resume()
    obs = _Observation(MonitorInfo(1, 0, 0, 100, 100), '', '')
    engine._execute_batch(1, [{'tool': 'press_key'}], obs, context, None)
    engine.tool_registry.execute.assert_not_called()


def test_changed_target_after_pause_is_rejected() -> None:
    from core.agent.react_loop import _PauseFocusError

    verifier = MagicMock()
    verifier.foreground_id.return_value = 22
    engine = ReActEngine(MagicMock(), MagicMock(), step_verifier=verifier)
    pause = TaskPause()
    pause.capture_target((11, 1, 2, 'Class', 'Title'))
    pause.toggle()
    timer = threading.Timer(0.08, pause.resume)
    timer.start()
    with pytest.raises(_PauseFocusError):
        engine._wait_for_pause(_RunContext(time.monotonic() + 2, 4, pause_control=pause), 1, None)
    timer.join()


def test_run_reobserves_after_pause_during_planning() -> None:
    verifier = MagicMock()
    engine = ReActEngine(MagicMock(), MagicMock(), step_verifier=verifier)
    pause = TaskPause()
    region = MonitorInfo(1, 0, 0, 100, 100)
    observations = [
        _Observation(region, "До паузы", ""),
        _Observation(region, "После паузы", "", evidence=(GoalEvidence("uia", "Готово"),)),
    ]

    def plan(_goal: str, step: int, *_args: object) -> list[dict[str, object]]:
        if step == 1:
            pause.toggle()
            pause.resume()
            return [{"tool": "press_key", "parameters": {"key": "enter"}}]
        return [{"tool": "finish_task", "parameters": {"success": True, "evidence": "Готово"}}]

    with (
        patch.object(engine, "_observe", side_effect=observations) as observe,
        patch.object(engine, "_plan_step_actions", side_effect=plan),
    ):
        result = engine.run_task("Проверить окно", pause_control=pause)
    assert result.status == "succeeded"
    assert observe.call_count == 2
    engine.tool_registry.execute.assert_not_called()
