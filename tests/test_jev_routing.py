"""Проверяет опциональный подбор приложения через OpenCode."""

import json
from pathlib import Path
from threading import Event, Lock, Thread
from unittest.mock import Mock

import pytest
import requests

from core.app_finder import AppInfo
from core.routing.intent_router import Intent, RouteResult
from core.routing.jev import suggest_application
from main import GupkaCommanderApp


def test_missing_key_keeps_command_local(monkeypatch) -> None:
    monkeypatch.delenv("OPENCODE_API_KEY", raising=False)
    request = Mock()
    monkeypatch.setattr("core.routing.jev.requests.post", request)
    assert suggest_application("Vidia", ["NVIDIA App", "NVIDIA Control Panel"]) is None
    request.assert_not_called()


def test_suggestion_uses_only_listed_applications(monkeypatch) -> None:
    monkeypatch.setenv("OPENCODE_API_KEY", "fake-key")
    request = Mock()
    monkeypatch.setattr("core.routing.jev.requests.post", request)
    answer = {"choice": "app_1", "probabilities": {"app_1": 0.92}}
    request.return_value.json.return_value = {"answers": {"app": answer}}
    assert suggest_application("Vidia", ["NVIDIA Control Panel", "NVIDIA App"]) == 1
    payload = json.loads(request.call_args.kwargs["data"])
    assert payload["model"] == "jev-1.13-free"
    assert payload["state"] == "Vidia"
    assert payload["questions"]["app"]["criteria"]["app_1"] == "NVIDIA App"
    answer.update(choice="unknown", probabilities={"unknown": 1.0})
    assert suggest_application("Vidia", ["NVIDIA Control Panel", "NVIDIA App"]) is None


def test_jev_timeout_preserves_local_choices(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OPENCODE_API_KEY", "fake-key")
    monkeypatch.setattr("core.routing.jev.requests.post", Mock(side_effect=requests.Timeout))
    assert suggest_application("Vidia", ["NVIDIA App", "NVIDIA Control Panel"]) is None


def test_jev_rejects_scores_outside_probability_range(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OPENCODE_API_KEY", "fake-key")
    request = Mock()
    request.return_value.json.return_value = {
        "answers": {"app": {"choice": "app_0", "probabilities": {"app_0": "Infinity"}}}
    }
    monkeypatch.setattr("core.routing.jev.requests.post", request)
    assert suggest_application("Vidia", ["NVIDIA App", "NVIDIA Control Panel"]) is None


def test_cancelled_jev_does_not_wait_or_start_another_request(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    started, release, cancel = Event(), Event(), Event()
    request_lock = Lock()
    monkeypatch.setenv("OPENCODE_API_KEY", "fake-key")
    monkeypatch.setattr("core.routing.jev._REQUEST_IN_FLIGHT", request_lock)

    def request(*_args: object, **_kwargs: object) -> Mock:
        started.set()
        assert release.wait(5)
        response = Mock()
        response.json.return_value = {
            "answers": {"app": {"choice": "app_0", "probabilities": {"app_0": 0.99}}}
        }
        return response

    http = Mock(side_effect=request)
    monkeypatch.setattr("core.routing.jev.requests.post", http)
    candidates = ["NVIDIA App", "NVIDIA Control Panel"]
    outcomes: list[int | None] = []
    worker = Thread(
        target=lambda: outcomes.append(suggest_application("Vidia", candidates, abort_event=cancel))
    )
    worker.start()
    try:
        assert started.wait(2)
        cancel.set()
        worker.join(1)
        assert outcomes == [None]
        assert suggest_application("Vidia", candidates, abort_event=Event()) is None
        http.assert_called_once()
    finally:
        release.set()
        worker.join(2)
        assert request_lock.acquire(timeout=2)
        request_lock.release()


@pytest.mark.parametrize("llm", [{"jev_routing": False}, []])
def test_ambiguous_open_stays_local_with_disabled_jev(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, llm: object
) -> None:
    config = tmp_path / "settings.json"
    config.write_text(json.dumps({"models": {"llm": llm}}), encoding="utf-8")
    monkeypatch.setattr("main.get_config_path", lambda _: config)
    request = Mock()
    monkeypatch.setattr("main.suggest_application", request)
    controller = Mock()
    controller.app_finder.find.return_value = [
        AppInfo("Редактор А", "a.exe", "fixture"), AppInfo("Редактор Б", "b.exe", "fixture")
    ]
    reply = GupkaCommanderApp._handle_open_app(controller, RouteResult(Intent.OPEN_APP, "Редактор"))
    assert "1. Редактор А, 2. Редактор Б" in reply
    request.assert_not_called()
    controller._open_selected_app.assert_not_called()
