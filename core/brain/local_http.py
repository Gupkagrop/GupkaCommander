"""Транспорт моделей с прерыванием ожидания и генерации."""

from __future__ import annotations

import http.client
import json
import socket
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import Any
from urllib.parse import urlsplit

import requests


def check_request(
    cancelled: Callable[[], bool] | None,
    deadline: float | None,
) -> None:
    """Различает отмену пользователем и исчерпание времени всей задачи."""
    if cancelled is not None and cancelled():
        raise InterruptedError("Генерация отменена.")
    if deadline is not None and time.monotonic() >= deadline:
        raise TimeoutError("Истёк бюджет времени задачи.")


def is_loopback_http(url: str) -> bool:
    """Определяет адрес, доступный напрямую через локальный HTTP."""
    target = urlsplit(url)
    return target.scheme == "http" and target.hostname in {"localhost", "127.0.0.1", "::1"}


def _monitor_socket(
    connection: socket.socket,
    done: threading.Event,
    cancelled: Callable[[], bool] | None,
    deadline: float | None,
) -> None:
    while not done.wait(0.04):
        try:
            check_request(cancelled, deadline)
        except (InterruptedError, TimeoutError):
            try:
                connection.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            return


@contextmanager
def post_cancellable(
    url: str,
    payload: dict[str, Any],
    timeout: float,
    cancelled: Callable[[], bool] | None,
    deadline: float | None,
    *,
    openrouter_key: str = "",
) -> Iterator[http.client.HTTPResponse]:
    """Закрывает сокет при отмене, даже если сервер ещё готовит первый токен."""
    check_request(cancelled, deadline)
    target = urlsplit(url)
    headers = {"Content-Type": "application/json", "Connection": "close"}
    conn: http.client.HTTPConnection
    if openrouter_key:
        if target.scheme != "https" or target.netloc != "openrouter.ai":
            raise ValueError("Облачный ключ разрешён только для HTTPS OpenRouter.")
        connect_timeout = min(timeout, 5.0)
        if deadline is not None:
            connect_timeout = min(connect_timeout, max(0.001, deadline - time.monotonic()))
        conn = http.client.HTTPSConnection("openrouter.ai", timeout=connect_timeout)
        headers["Authorization"] = f"Bearer {openrouter_key}"
    else:
        conn = http.client.HTTPConnection(target.hostname or "", target.port, timeout=timeout)
    done = threading.Event()
    watcher: threading.Thread | None = None
    try:
        conn.connect()
        assert conn.sock is not None
        check_request(cancelled, deadline)
        if openrouter_key:
            conn.sock.settimeout(timeout)
        watcher = threading.Thread(
            target=_monitor_socket, args=(conn.sock, done, cancelled, deadline), daemon=True
        )
        watcher.start()
        path = target.path + (f"?{target.query}" if target.query else "")
        conn.request(
            "POST", path, body=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers=headers,
        )
        with conn.getresponse() as response:
            yield response
        check_request(cancelled, deadline)
    except (OSError, http.client.HTTPException) as exc:
        check_request(cancelled, deadline)
        raise requests.ConnectionError(type(exc).__name__) from exc
    finally:
        done.set()
        conn.close()
        if watcher is not None:
            watcher.join()
