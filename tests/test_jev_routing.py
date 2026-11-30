"""Проверяет опциональный подбор приложения через OpenCode."""

import json
from unittest.mock import Mock

from core.routing.jev import suggest_application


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
