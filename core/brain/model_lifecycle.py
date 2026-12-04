"""Прогрев и освобождение локальной модели с учётом активных задач."""

from __future__ import annotations

import json
import logging
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, replace
from enum import StrEnum
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Any

import requests

from core.brain.llama_manager import LlamaServerManager
from core.brain.llm_client import DEFAULT_CHAT_SYSTEM_PROMPT

logger = logging.getLogger(__name__)
PREFERRED_BACKEND_FILE = "llama-preferred.json"


def save_preferred_backend(bin_dir: Path, backend: str, binary: Path) -> None:
    """Сохраняет победителя сравнительного замера для следующего запуска."""
    relative = binary.relative_to(bin_dir).as_posix()
    with NamedTemporaryFile(mode="w", encoding="utf-8", dir=bin_dir, delete=False) as file:
        json.dump({"backend": backend, "binary": relative}, file)
    staged = Path(file.name)
    try:
        staged.replace(bin_dir / PREFERRED_BACKEND_FILE)
    finally:
        staged.unlink(missing_ok=True)


class ModelState(StrEnum):
    """Состояние модели для пользовательского интерфейса."""

    UNLOADED = "unloaded"
    LOADING = "loading"
    WARMING = "warming"
    READY = "ready"
    UNLOADING = "unloading"
    ERROR = "error"


@dataclass(frozen=True)
class ModelStatus:
    """Снимок состояния запуска без данных пользовательского запроса."""

    state: ModelState = ModelState.UNLOADED
    backend: str = ""
    binary: Path | None = None
    model: str = ""
    detail: str = ""
    startup_ms: int | None = None
    warmup_ms: int | None = None
    engine_version: str = ""
    gpu_layers: int | None = None
    vram_mb: int | None = None


class ModelLifecycle:
    """Выдаёт задачи одной модели и выгружает её только в простое."""

    def __init__(
        self,
        manager: LlamaServerManager,
        idle_seconds: float = 15 * 60,
        warmup: Callable[[], None] | None = None,
    ) -> None:
        self._manager = manager
        self._idle_seconds = idle_seconds
        self._warmup = warmup or self._warmup_chat
        self._condition = threading.Condition()
        self._closed = threading.Event()
        self._status = ModelStatus()
        self._idle_timer: threading.Timer | None = None
        self._active = 0
        self._preferred: tuple[str, Path] | None = None

    @property
    def status(self) -> ModelStatus:
        """Возвращает потокобезопасный снимок запуска."""
        with self._condition:
            return self._status

    def _publish(self, status: ModelStatus) -> None:
        with self._condition:
            self._status = status
            self._condition.notify_all()
        if status.state in {ModelState.READY, ModelState.ERROR}:
            logger.info(
                "model=%s state=%s backend=%s version=%s layers=%s vram_mib=%s "
                "startup_ms=%s warmup_ms=%s detail=%s",
                status.model,
                status.state,
                status.backend,
                status.engine_version,
                status.gpu_layers,
                status.vram_mb,
                status.startup_ms,
                status.warmup_ms,
                status.detail,
            )

    def preload(self) -> None:
        """Начинает загрузку в фоне, объединяя параллельные запросы запуска."""
        with self._condition:
            if self._closed.is_set() or self._status.state not in {
                ModelState.UNLOADED,
                ModelState.ERROR,
            }:
                return
            self._publish(ModelStatus(ModelState.LOADING))
            threading.Thread(target=self._load, name="ModelPreload", daemon=True).start()

    @contextmanager
    def reserve(self) -> Iterator[None]:
        """Удерживает ресурсы на время исполнения задачи, включая быстрые команды."""
        with self._condition:
            self._active += 1
            self._cancel_timer()
        try:
            yield
        finally:
            with self._condition:
                self._active -= 1
                self._schedule_idle()

    def wait_ready(self, cancelled: Callable[[], bool] | None = None) -> bool:
        """Ожидает общий запуск, позволяя немедленно отменить ожидание."""
        with self._condition:
            if (
                self._status.state == ModelState.READY
                and self._status.binary is not None
                and not self._manager.is_running_managed()
            ):
                self._publish(ModelStatus(ModelState.ERROR, detail="Процесс модели завершился."))
            retry = self._status.state == ModelState.UNLOADING
            self.preload()
            while not self._closed.is_set():
                if cancelled is not None and cancelled():
                    raise InterruptedError("Запрос отменён во время запуска модели.")
                state = self._status.state
                if state == ModelState.UNLOADED and retry:
                    retry = False
                    self.preload()
                elif state in {ModelState.READY, ModelState.ERROR, ModelState.UNLOADED}:
                    return state == ModelState.READY
                self._condition.wait(0.05)
        return False

    def release_idle(self) -> bool:
        """Останавливает управляемый сервер в фоне, если он свободен."""
        with self._condition:
            if (
                self._active
                or self._status.state != ModelState.READY
                or self._status.binary is None
            ):
                return False
            self._cancel_timer()
            self._publish(replace(self._status, state=ModelState.UNLOADING))
            threading.Thread(target=self._unload, name="ModelUnload", daemon=True).start()
            return True

    def _unload(self) -> None:
        self._manager.stop()
        self._publish(ModelStatus())

    def close(self) -> None:
        """Отключает автозапуск и таймер перед остановкой процесса приложения."""
        with self._condition:
            self._closed.set()
            self._cancel_timer()
            self._condition.notify_all()

    def _cancel_timer(self) -> None:
        if self._idle_timer is not None:
            self._idle_timer.cancel()
            self._idle_timer = None

    def _schedule_idle(self) -> None:
        if (
            self._closed.is_set()
            or self._active
            or self._status.state != ModelState.READY
            or self._status.binary is None
        ):
            return
        self._cancel_timer()
        timer = threading.Timer(self._idle_seconds, self._expire_idle)
        timer.daemon = True
        self._idle_timer = timer
        timer.start()

    def _expire_idle(self) -> None:
        with self._condition:
            if self._idle_timer is threading.current_thread():
                self.release_idle()

    def _candidates(self) -> list[tuple[str, Path]]:
        candidates = self._manager.model_backends()
        preferred = self._preferred or self._read_preferred(candidates)
        if preferred in candidates:
            assert preferred is not None
            return [preferred, *(entry for entry in candidates if entry != preferred)]
        return candidates

    def _read_preferred(self, candidates: list[tuple[str, Path]]) -> tuple[str, Path] | None:
        root = self._manager.bin_dir
        try:
            saved = json.loads((root / PREFERRED_BACKEND_FILE).read_text(encoding="utf-8"))
            expected = saved["backend"], root / saved["binary"]
            return next((entry for entry in candidates if entry == expected), None)
        except (OSError, ValueError, KeyError, TypeError):
            return None

    def _load(self) -> None:
        try:
            if self._manager.is_server_healthy():
                self._publish(ModelStatus(ModelState.READY, backend="external"))
                return
            self._load_candidates()
        except Exception as exc:
            logger.warning("Ошибка запуска локальной модели: %s", type(exc).__name__)
            self._manager.stop()
            self._publish(ModelStatus(ModelState.ERROR, detail="Не удалось запустить модель."))

    def _load_candidates(self) -> None:
        reasons: list[str] = []
        model, _ = self._manager.find_model_paths()
        candidates = self._candidates() if model is not None else []
        for backend, binary in candidates:
            if self._closed.is_set():
                return
            assert model is not None
            status = ModelStatus(ModelState.LOADING, backend, binary, model.name)
            loaded = self._load_backend(status)
            if self._closed.is_set():
                self._manager.stop()
                return
            if loaded.state == ModelState.READY:
                self._preferred = backend, binary
                if reasons:
                    self._remember_fallback(backend, binary)
                self._publish(replace(loaded, detail=" ".join(reasons)))
                with self._condition:
                    self._schedule_idle()
                self._manager.start_tts(cancelled=self._closed.is_set)
                return
            self._manager.stop()
            reasons.append(f"{backend} ({binary.parent.name}): {loaded.detail}")
        detail = " ".join(reasons) or "Установите движок llama.cpp и веса локальной модели."
        self._publish(ModelStatus(ModelState.ERROR, detail=detail))

    def _remember_fallback(self, backend: str, binary: Path) -> None:
        """Сохраняет рабочий резервный движок после подтверждённого прогрева."""
        try:
            save_preferred_backend(self._manager.bin_dir, backend, binary)
        except (OSError, ValueError) as exc:
            logger.debug("Не удалось сохранить резервный движок: %s", exc)

    def _load_backend(self, status: ModelStatus) -> ModelStatus:
        self._publish(status)
        assert status.binary is not None
        started = time.monotonic()
        if not self._manager.start_model(status.binary, self._closed.is_set):
            return replace(status, state=ModelState.ERROR, detail="Сервер не стал готов.")
        layers = self._manager.gpu_layers_loaded()
        if status.backend in {"cuda", "vulkan"} and layers == 0:
            return replace(status, state=ModelState.ERROR, detail="Слои GPU не загружены.")
        status = replace(
            status,
            state=ModelState.WARMING,
            startup_ms=round((time.monotonic() - started) * 1000),
            gpu_layers=layers,
            engine_version=self._manager.engine_version(),
        )
        self._publish(status)
        started = time.monotonic()
        try:
            self._warmup()
        except requests.Timeout:
            return replace(status, state=ModelState.ERROR, detail="Прогрев превысил таймаут.")
        except (requests.RequestException, ValueError, KeyError, IndexError, TypeError):
            return replace(status, state=ModelState.ERROR, detail="Ошибка ответа на прогрев.")
        return replace(
            status,
            state=ModelState.READY,
            warmup_ms=round((time.monotonic() - started) * 1000),
            vram_mb=self._manager.vram_used_mb(),
        )

    def _warmup_chat(self) -> None:
        """Проверяет реальное выполнение запроса после ответа health."""
        url = f"http://{self._manager.host}:{self._manager.port}/v1/chat/completions"
        body: dict[str, Any] = {
            "messages": [
                {"role": "system", "content": DEFAULT_CHAT_SYSTEM_PROMPT},
                {"role": "user", "content": "Ответь одним словом: готов."},
            ],
            "max_tokens": 4,
            "temperature": 0,
            "chat_template_kwargs": {"enable_thinking": False},
        }
        with requests.post(url, json=body, timeout=(2, 45)) as response:
            response.raise_for_status()
            if not response.json()["choices"][0]["message"].get("content"):
                raise ValueError("Пустой ответ на прогрев модели.")
