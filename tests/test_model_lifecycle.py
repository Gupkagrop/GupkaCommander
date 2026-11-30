"""Регрессии прогрева, выгрузки и отмены запроса локальной модели."""

from __future__ import annotations

import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from core.brain.llama_manager import LlamaServerManager
from core.brain.llm_client import LocalLLMClient
from core.brain.model_lifecycle import ModelLifecycle, ModelState


def _mock_manager(tmp_path: Path) -> MagicMock:
    manager = MagicMock(spec=LlamaServerManager)
    manager.find_model_paths.return_value = (tmp_path / "test.gguf", None)
    manager.bin_dir = tmp_path
    manager.is_server_healthy.return_value = False
    manager.model_backends.return_value = [
        ("cuda", tmp_path / "cuda" / "llama-server.exe"),
        ("vulkan", tmp_path / "vulkan" / "llama-server.exe"),
    ]
    manager.gpu_layers_loaded.return_value = 33
    return manager


def test_warmup_is_shared_and_task_prevents_unload(tmp_path: Path) -> None:
    manager = _mock_manager(tmp_path)
    entered = threading.Event()
    resume = threading.Event()

    def warmup() -> None:
        entered.set()
        assert resume.wait(3)

    lifecycle = ModelLifecycle(manager, warmup=warmup)
    try:
        lifecycle.preload()
        assert entered.wait(2)
        assert lifecycle.status.state == ModelState.WARMING
        with pytest.raises(InterruptedError):
            lifecycle.wait_ready(cancelled=lambda: True)
        lifecycle.preload()
        with lifecycle.reserve():
            resume.set()
            assert lifecycle.wait_ready()
            assert not lifecycle.release_idle()
            manager.start_model.assert_called_once()
        assert lifecycle.release_idle()
    finally:
        resume.set()
        lifecycle.close()


def test_failed_backend_falls_back_and_is_retried_first_next_time(tmp_path: Path) -> None:
    manager = _mock_manager(tmp_path)
    manager.start_model.side_effect = [False, True, True]
    lifecycle = ModelLifecycle(manager, warmup=lambda: None)
    try:
        assert lifecycle.wait_ready()
        assert lifecycle.status.backend == "vulkan"
        assert "cuda" in lifecycle.status.detail
        assert lifecycle.release_idle()
        assert lifecycle.wait_ready()
        attempts = [call.args[0].parent.name for call in manager.start_model.call_args_list]
        assert attempts == ["cuda", "vulkan", "vulkan"]
    finally:
        lifecycle.close()


@pytest.mark.parametrize("stream", [False, True])
def test_cancellation_interrupts_local_http_before_response(stream: bool) -> None:
    requested = threading.Event()
    finished = threading.Event()

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            self.rfile.read(int(self.headers["Content-Length"]))
            requested.set()
            finished.wait(4)

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        client = LocalLLMClient(api_base=f"http://127.0.0.1:{server.server_port}/v1")
        try:
            with pytest.raises(InterruptedError):
                if stream:
                    list(client.generate_response_stream("Проверка", cancelled=requested.is_set))
                else:
                    client.plan_actions("Проверка", cancelled=requested.is_set)
            assert requested.is_set()
        finally:
            finished.set()
            server.shutdown()
            worker.join()


def test_expired_deadline_does_not_generate_fallback() -> None:
    client = LocalLLMClient()
    with pytest.raises(TimeoutError):
        client.plan_actions("Открой Блокнот", deadline=time.monotonic() - 1)
