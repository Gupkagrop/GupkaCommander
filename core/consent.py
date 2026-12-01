"""Одноразовое подтверждение действия с привязкой к снимку цели."""

import re
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from typing import Any

_EFFECT = re.compile(
    r"\b(?:delete|remove|erase|clear|overwrite|send|post|publish|submit|pay|purchase|"
    r"install|uninstall|discard|удал\w*|стер\w*|очист\w*|перезапис\w*|отправ\w*|"
    r"опубликов\w*|оплат\w*|куп\w*|установ\w*|деинстал\w*|не\s+сохранять)\b",
    re.IGNORECASE,
)
_TASK_DEADLINE: ContextVar[float | None] = ContextVar("consent_task_deadline", default=None)
_READ_ONLY_SHELL = re.compile(
    r"(?:get-date|get-location|pwd|whoami|ipconfig|hostname|"
    r"(?:get-process|get-service|get-childitem|ls|dir|"
    r"get-content|test-path|write-output|echo)(?: +[\w.:'\"\\ /-]+)?)",
    re.IGNORECASE,
)


def has_bound_shell_effect(command: str) -> bool:
    """Разрешает только простые операции чтения без выражений и перенаправления."""
    return bool(_READ_ONLY_SHELL.fullmatch(command.strip()))


@contextmanager
def consent_deadline(deadline: float) -> Iterator[None]:
    token = _TASK_DEADLINE.set(deadline)
    try:
        yield
    finally:
        _TASK_DEADLINE.reset(token)


def unbound_effect(tool: str, params: dict[str, Any], observation: str) -> bool:
    """Распознаёт известные названия операций с необратимым эффектом."""
    if tool == "click_ui_element":
        return bool(_EFFECT.search(str(params.get("element_name", ""))))
    if tool == "browser_click":
        index = str(params.get("index", ""))
        line = next(
            (line for line in observation.splitlines() if line.startswith(f"[{index}]")), ""
        )
        return bool(_EFFECT.search(line))
    if tool == "run_command":
        return bool(_EFFECT.search(str(params.get("command", ""))))
    return False


class ConsentRequiredError(PermissionError):
    """Исполнитель обнаружил действие, для которого требуется согласие."""


@dataclass(frozen=True)
class ConsentTarget:
    """Данные действия и установленной исполнителем идентичности цели."""

    action: str
    target: str
    effect: str
    identity: tuple[object, ...] = ()


@dataclass
class ConsentGrant:
    """Одноразовое разрешение, недействительное после истечения срока."""

    target: ConsentTarget
    deadline: float
    _used: bool = field(default=False, init=False, repr=False)
    _lock: threading.Lock = field(default_factory=threading.Lock, init=False, repr=False)

    def consume(self, current: ConsentTarget | None, cancelled: bool = False) -> bool:
        """Атомарно расходует разрешение, включая неудачные попытки."""
        with self._lock:
            if self._used:
                return False
            self._used = True
            return (
                not cancelled
                and time.monotonic() < self.deadline
                and current == self.target
                and bool(
                    self.target.action
                    and self.target.target
                    and self.target.effect
                    and self.target.identity
                )
            )


def request_consent(
    target: ConsentTarget,
    confirm: Callable[[ConsentTarget, float], bool] | None,
    timeout: float = 30.0,
) -> ConsentGrant | None:
    """Запрашивает согласие; отсутствие ответа или ошибка означает отказ."""
    if (
        confirm is None
        or timeout <= 0
        or not (target.action and target.target and target.effect and target.identity)
    ):
        return None
    deadline = time.monotonic() + timeout
    task_deadline = _TASK_DEADLINE.get()
    if task_deadline is not None:
        deadline = min(deadline, task_deadline)
    if time.monotonic() >= deadline:
        return None
    try:
        approved = confirm(target, deadline)
    except Exception:
        return None
    if not approved or time.monotonic() >= deadline:
        return None
    return ConsentGrant(target, deadline)
