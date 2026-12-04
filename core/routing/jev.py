"""Выбор одного из локально найденных приложений через OpenCode System One."""

import json
import os
from collections.abc import Sequence

import requests


def suggest_application(query: str, names: Sequence[str]) -> int | None:
    """Передаёт только поисковую фразу и названия кандидатов после включения опции."""
    key = os.getenv("OPENCODE_API_KEY")
    if not key or len(names) < 2:
        return None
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
