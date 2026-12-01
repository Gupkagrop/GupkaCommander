"""Проверки аварийных границ контрольных точек."""

from pathlib import Path
from unittest.mock import MagicMock, patch

from core.agent.checkpoint_store import CheckpointStore
from core.agent.react_loop import ReActEngine
from core.brain.llm_client import LocalLLMClient


def test_pending_survives_restart_and_cannot_resume(tmp_path: Path) -> None:
    path = tmp_path / "checkpoints.db"
    store = CheckpointStore(path)
    run_id = store.start("Открыть окно")
    store.pending(run_id)
    restarted = CheckpointStore(path)
    assert restarted.latest_unfinished().state == "pending"
    registry = MagicMock()
    engine = ReActEngine(MagicMock(spec=LocalLLMClient), registry, checkpoint_store=restarted)
    with patch.object(engine, "_run_steps") as run_steps:
        result = engine.run_task("Открыть окно", resume_id=run_id, resume_confirmed=True)
    assert result.status == "blocked"
    run_steps.assert_not_called()
    registry.execute.assert_not_called()


def test_verified_checkpoint_requires_fresh_consent(tmp_path: Path) -> None:
    store = CheckpointStore(tmp_path / "checkpoints.db")
    run_id = store.start("Открыть окно")
    store.pending(run_id)
    store.verified(run_id, {"tool": "open_application", "success": True})
    checkpoint = CheckpointStore(store.path).load(run_id)
    assert checkpoint is not None
    assert checkpoint.state == "ready"
    assert len(checkpoint.steps) == 1
    registry = MagicMock()
    engine = ReActEngine(MagicMock(spec=LocalLLMClient), registry, checkpoint_store=store)
    with patch.object(engine, "_run_steps") as run_steps:
        result = engine.run_task("Открыть окно", resume_id=run_id)
    assert result.status == "blocked"
    run_steps.assert_not_called()


def test_crash_after_action_leaves_pending(tmp_path: Path) -> None:
    import time

    import pytest

    from core.agent.react_loop import _RunContext
    from core.agent.step_verifier import StateSnapshot
    from core.vision.monitor_manager import MonitorInfo

    store = CheckpointStore(tmp_path / "checkpoints.db")
    run_id = store.start("test")
    registry = MagicMock()
    registry.infer_engine.return_value = "Fast-Path"
    registry.execute.side_effect = SystemExit("crash")
    engine = ReActEngine(MagicMock(spec=LocalLLMClient), registry, checkpoint_store=store)
    context = _RunContext(time.monotonic() + 30, 2, checkpoint_id=run_id)
    monitor = MonitorInfo(index=1, left=0, top=0, width=100, height=100, is_primary=True)
    with (
        patch.object(engine, "_snapshot", return_value=StateSnapshot()),
        patch.object(engine, "_check_budget"),
        pytest.raises(SystemExit),
    ):
        engine._execute_action_item(1, "open_application", {}, monitor, context, None, None)
    checkpoint = CheckpointStore(store.path).load(run_id)
    assert checkpoint is not None
    assert checkpoint.state == "pending"
    assert checkpoint.steps == []


def test_resume_does_not_repeat_a_verified_action(tmp_path: Path) -> None:
    import time

    from core.agent.react_loop import _RunContext

    store = CheckpointStore(tmp_path / "checkpoints.db")
    engine = ReActEngine(MagicMock(spec=LocalLLMClient), MagicMock(), checkpoint_store=store)
    step = {"tool": "open_application", "params": {"app_name": "notepad"}}
    context = _RunContext(time.monotonic() + 10, 2, steps=[step], resumed_steps=1)
    assert not engine._can_act("open_application", step["params"], MagicMock(), context, 0)
    assert "уже подтверждён" in context.hint
