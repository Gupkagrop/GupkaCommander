"""Выбор одного из локально найденных приложений через OpenCode System One."""

import json
import os
import time
from collections.abc import Sequence
from concurrent.futures import Future
from threading import Event, Lock, Thread

import requests

_REQUEST_IN_FLIGHT = Lock()


def suggest_application(
    query: str, names: Sequence[str], *, abort_event: Event | None = None
) -> int | None:
    """Передаёт только поисковую фразу и названия кандидатов после включения опции."""
    key = os.getenv("OPENCODE_API_KEY")
    if not key or len(names) < 2 or (abort_event is not None and abort_event.is_set()):
        return None
    if abort_event is None:
        return _request_suggestion(query, names, key)
    if not _REQUEST_IN_FLIGHT.acquire(blocking=False):
        return None
    outcome: Future[int | None] = Future()
    candidates = tuple(names)

    def request() -> None:
        try:
            outcome.set_result(
                None if abort_event.is_set() else _request_suggestion(query, candidates, key)
            )
        except Exception as exc:
            outcome.set_exception(exc)
        finally:
            _REQUEST_IN_FLIGHT.release()

    try:
        Thread(target=request, name="JevSuggestion", daemon=True).start()
    except RuntimeError:
        _REQUEST_IN_FLIGHT.release()
        return None
    deadline = time.monotonic() + 6
    while not abort_event.is_set():
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            break
        try:
            suggestion = outcome.result(timeout=min(0.04, remaining))
        except TimeoutError:
            continue
        return None if abort_event.is_set() else suggestion
    return None


def _request_suggestion(query: str, names: Sequence[str], key: str) -> int | None:
    """Выполняет ограниченный запрос и проверяет допустимость ответа."""
    choices = {f"app_{index}": name for index, name in enumerate(names)}
    criteria = {**choices, "unknown": "Ambiguous request or no matching application"}
    question = {
        "type": "choice",
        "instructions": "Select the application the user named, allowing for speech errors.",
        "criteria": criteria,
    }
    try:
        response = requests.post(
            "https://opencode.ai/inference/systemone/v1/systemone",
            data=json.dumps(
                {"model": "jev-1.13-free", "state": query, "questions": {"app": question}}
            ),
            headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
            timeout=(2, 4),
            allow_redirects=False,
        )
        response.raise_for_status()
        answer = response.json()["answers"]["app"]
        choice = answer["choice"]
        if choice in choices and 0.85 <= float(answer["probabilities"][choice]) <= 1:
            return list(choices).index(choice)
    except (requests.RequestException, KeyError, ValueError, TypeError):
        pass
    return None
