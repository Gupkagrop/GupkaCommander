import pytest

from core.routing.intent_router import ExecutionTier, Intent, IntentRouter
from scripts.benchmark_voice import allowed_route, corpus, english_corpus


@pytest.mark.parametrize("case", english_corpus(), ids=lambda case: case.phrase)
def test_english_voice_routes(case):
    assert allowed_route(IntentRouter().route(case.phrase), case)


@pytest.mark.parametrize("query", [
    "Open Notepad and type a message",
    "Launch Calculator then open Notepad",
    "Open Notepad and then close it",
])
def test_english_compound_is_autonomous(query):
    assert IntentRouter().route(query).tier == ExecutionTier.AUTONOMOUS_AGENT


@pytest.mark.parametrize("query", [
    "Can you explain how to open Notepad?",
    "What does turn the volume up mean?",
    "Open relationships are complicated",
])
def test_english_conversation_does_not_trigger_commands(query):
    result = IntentRouter().route(query)
    assert result.intent not in (Intent.OPEN_APP, Intent.VOLUME_CONTROL)


def test_default_voice_corpus_remains_russian():
    assert len(corpus()) == 20
