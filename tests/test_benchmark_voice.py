"""Проверки правил приёмки голоса и ограничения целей."""

from core.routing.intent_router import ExecutionTier, Intent, IntentRouter, RouteResult
from scripts.benchmark_voice import WINDOW_TITLE, VoiceCase, accepted, allowed_route, corpus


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
