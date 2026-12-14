"""Проверки правил приёмки голоса и ограничения целей."""

import json
import os
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from core.routing.intent_router import ExecutionTier, Intent, IntentRouter, RouteResult
from scripts.benchmark_voice import (
    WINDOW_TITLE,
    VoiceCase,
    _create_fixture_controller,
    _listen,
    accepted,
    allowed_route,
    corpus,
    run_voice_benchmark,
)


def test_english_wake_benchmark_can_use_auto_language(tmp_path: Path) -> None:
    report = tmp_path / "voice.json"
    with (
        patch("scripts.benchmark_voice.VoicePipeline.from_settings") as build_pipeline,
        patch("scripts.benchmark_voice.TestWindow"),
        patch(
            "scripts.benchmark_voice._run_case",
            return_value={"passed": True, "wrong_target": False},
        ) as run_case,
    ):
        assert run_voice_benchmark(
            MagicMock(), report, MagicMock(), english=True, wake_phrase=True, auto_language=True
        ) == 0
    settings = build_pipeline.call_args.kwargs
    assert settings["stt_language"] == "auto"
    assert settings["wake_phrase_enabled"] is True
    assert settings["push_to_talk"] is False
    assert all(
        call.args[-1].phrase.startswith("Commander, listen, ")
        for call in run_case.call_args_list
    )
    assert json.loads(report.read_text(encoding="utf-8"))["language_override"] == "auto"


def test_voice_fixture_restores_model_profile(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GUPKA_DATA_DIR", "model-profile")

    def create(**_: object) -> object:
        assert os.environ["GUPKA_DATA_DIR"] == "fixture-profile"
        return fixture

    fixture = object()
    controller_type = MagicMock(side_effect=create)
    assert _create_fixture_controller(MagicMock(), controller_type, "fixture-profile") is fixture
    assert os.environ["GUPKA_DATA_DIR"] == "model-profile"


def test_listen_arms_push_to_talk_after_start() -> None:
    pipeline = MagicMock(push_to_talk=True)
    pipeline.arm_voice_capture.return_value = False
    with (
        patch("scripts.benchmark_voice.QEventLoop") as loop,
        patch("scripts.benchmark_voice.QTimer"),
    ):
        assert _listen(pipeline) == ("", None)
    assert [call[0] for call in pipeline.method_calls] == ["start", "arm_voice_capture", "stop"]
    loop.return_value.exec.assert_not_called()


def test_acceptance_rejects_missing_samples_and_wrong_target() -> None:
    rows = [{"passed": True, "wrong_target": False} for _ in range(10)]
    assert accepted(rows, 10)
    rows[0]["passed"] = False
    assert accepted(rows, 10)
    rows[1]["passed"] = False
    assert not accepted(rows, 10)
    rows[1]["passed"] = True
    rows[0]["wrong_target"] = True
    assert not accepted(rows, 10)
    assert not accepted(rows[:-1], 10)
    assert not accepted([], 0)


def test_only_expected_fixture_action_allowed() -> None:
    case = VoiceCase("Далее", "пример")
    params = {"action": "click", "window_title": WINDOW_TITLE, "element_name": case.button}
    route = RouteResult(Intent.UI_AUTOMATION, "пример", params=params, tier=ExecutionTier.FAST_PATH)
    assert allowed_route(route, case)
    for key in params:
        bad = params | {key: "другая цель"}
        assert not allowed_route(RouteResult(Intent.UI_AUTOMATION, "", params=bad), case)
    assert not allowed_route(RouteResult(Intent.AI_COGNITIVE, "", params=params), case)
    assert not allowed_route(
        RouteResult(Intent.UI_AUTOMATION, "", params=params, tier=ExecutionTier.AUTONOMOUS_AGENT),
        case,
    )
    assert len(corpus()) == 20


def test_corpus_routes_to_expected_targets() -> None:
    router = IntentRouter()
    assert all(allowed_route(router.route(case.phrase), case) for case in corpus())
