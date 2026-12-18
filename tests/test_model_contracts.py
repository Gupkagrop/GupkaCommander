import base64
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from core.brain.attachments import (
    AttachmentError,
    load_attachment,
    model_supports_attachment,
)
from core.brain.llm_client import LocalLLMClient, PlannerUnavailableError
from core.brain.model_settings import parse_local_model_settings


@pytest.fixture
def endpoint():
    requests = []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b'{"data":[{"id":"local:latest"}]}')

        def do_POST(self):
            data = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            requests.append(data)
            if data["messages"][-1]["content"] == "error":
                self.send_response(500)
                self.end_headers()
                return
            self.send_response(200)
            self.end_headers()
            if data.get("stream"):
                self.wfile.write(
                    (
                        'data: {"choices":[{"delta":{"content":"Привет"}}]}\n\n'
                        + "data: [DONE]\n\n"
                    ).encode()
                )
            else:
                tool = (
                    "inspect_ui_elements" if data["model"] == "vendor/cloud" else "open_application"
                )
                arguments = '{"app_name":"notepad"}'
                if "Проверка маршрута" in str(data["messages"][-1]["content"]):
                    tool = "finish_task"
                    arguments = '{"success":true,"evidence":"Итог окна","summary":"Итог окна"}'
                self.wfile.write(
                    json.dumps(
                        {
                            "choices": [
                                {
                                    "message": {
                                        "tool_calls": [
                                            {
                                                "function": {
                                                    "name": tool,
                                                    "arguments": arguments,
                                                }
                                            }
                                        ]
                                    }
                                }
                            ]
                        }
                    ).encode()
                )

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}/v1", requests
    finally:
        server.shutdown()
        thread.join()
        server.server_close()


def client(endpoint):
    return LocalLLMClient(api_base=endpoint[0], model_name="local", dialect="ollama")


def test_local_chat_streams_real_http_response(endpoint):
    assert "".join(client(endpoint).generate_response_stream("hello")) == "Привет"
    assert endpoint[1][0]["model"] == "local"


def test_local_planner_decodes_real_http_tool_call(endpoint):
    assert client(endpoint).plan_actions("open") == [
        {"tool": "open_application", "parameters": {"app_name": "notepad"}}
    ]


def test_planner_http_error_is_not_an_empty_success(endpoint):
    with pytest.raises(PlannerUnavailableError, match="500"):
        client(endpoint).plan_actions("error")


def test_cancel_before_request_sends_nothing(endpoint):
    with pytest.raises(InterruptedError):
        client(endpoint).plan_actions("open", cancelled=lambda: True)
    assert not endpoint[1]


def test_health_checks_selected_model(endpoint):
    assert client(endpoint).is_healthy()
    assert not LocalLLMClient(
        api_base=endpoint[0], model_name="other", dialect="ollama"
    ).is_healthy()


def test_excluded_tool_is_not_returned(endpoint):
    assert (
        client(endpoint).plan_actions("open", excluded_tools=frozenset({"open_application"})) == []
    )


def test_text_model_omits_screenshot(endpoint):
    model = LocalLLMClient(
        api_base=endpoint[0],
        model_name="local",
        dialect="ollama",
        supports_images=False,
    )
    model.plan_actions("read", image_b64="PRIVATE")
    assert "PRIVATE" not in json.dumps(endpoint[1])


def test_image_model_receives_screenshot(endpoint):
    model = LocalLLMClient(
        api_base=endpoint[0], model_name="local", dialect="ollama", supports_images=True
    )
    model.plan_actions("read", image_b64="aGVsbG8=")
    assert "aGVsbG8=" in json.dumps(endpoint[1])


def test_external_local_endpoint_must_be_loopback():
    with pytest.raises(ValueError):
        LocalLLMClient(api_base="http://example.com/v1", dialect="ollama")


def test_remote_ollama_setting_is_rejected():
    with pytest.raises(ValueError):
        parse_local_model_settings(
            {
                "models": {
                    "llm": {
                        "source": "ollama",
                        "model": "x",
                        "api_base": "http://example.com:11434/v1",
                    }
                }
            }
        )


def test_ollama_requires_selected_model():
    with pytest.raises(ValueError):
        parse_local_model_settings({"models": {"llm": {"source": "ollama", "model": ""}}})


def test_cloud_model_is_independent_of_local_choice():
    cfg = {
        "models": {
            "llm": {
                "source": "openrouter",
                "model": "local",
                "openrouter_model": "vendor/cloud",
            }
        }
    }
    assert parse_local_model_settings(cfg).model == "vendor/cloud"


def test_hybrid_text_permission_defaults_to_off():
    cfg = {
        "models": {
            "llm": {
                "source": "hybrid",
                "model": "local",
                "openrouter_model": "vendor/cloud",
            }
        }
    }
    assert not parse_local_model_settings(cfg).hybrid_cloud_text


def test_hybrid_text_permission_is_explicit():
    cfg = {
        "models": {
            "llm": {
                "source": "hybrid",
                "model": "local",
                "openrouter_model": "vendor/cloud",
                "hybrid_cloud_text": True,
            }
        }
    }
    assert parse_local_model_settings(cfg).hybrid_cloud_text


def test_text_attachment_is_utf8_and_preserves_content(tmp_path):
    path = tmp_path / "note.txt"
    path.write_text("Русский текст", encoding="utf-8")
    assert load_attachment(path).to_openrouter_part() == {
        "type": "text",
        "text": "Русский текст",
    }


def test_audio_attachment_preserves_bytes(tmp_path):
    path = tmp_path / "sample.wav"
    path.write_bytes(b"RIFFexample")
    part = load_attachment(path).to_openrouter_part()
    assert part["input_audio"]["format"] == "wav"
    assert base64.b64decode(part["input_audio"]["data"]) == b"RIFFexample"


def test_pdf_attachment_preserves_bytes(tmp_path):
    path = tmp_path / "report.pdf"
    path.write_bytes(b"%PDF-1.4 example")
    part = load_attachment(path).to_openrouter_part()
    assert part["file"]["filename"] == "report.pdf"
    assert base64.b64decode(part["file"]["file_data"].split(",", 1)[1]) == b"%PDF-1.4 example"


def test_rejects_non_utf8_text(tmp_path):
    path = tmp_path / "bad.txt"
    path.write_bytes(b"\xff")
    with pytest.raises(AttachmentError):
        load_attachment(path)


def test_attachment_capability_requires_catalog_evidence(tmp_path):
    path = tmp_path / "sample.wav"
    path.write_bytes(b"RIFF")
    attachment = load_attachment(path)
    assert model_supports_attachment({}, attachment) is None
    assert (
        model_supports_attachment({"architecture": {"input_modalities": ["text"]}}, attachment)
        is False
    )
    assert (
        model_supports_attachment({"architecture": {"input_modalities": ["audio"]}}, attachment)
        is True
    )


def test_profile_routes_complex_step_to_cloud_transport(tmp_path, monkeypatch, endpoint):
    import http.client
    from urllib.parse import urlsplit

    import win32gui
    from PySide6.QtWidgets import QApplication

    from main import GupkaCommanderApp

    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    monkeypatch.setenv("GUPKA_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("OPENROUTER_API_KEY", "fixture")
    settings = tmp_path / "config" / "settings.json"
    settings.parent.mkdir()
    settings.write_text(
        json.dumps(
            {
                "models": {
                    "llm": {
                        "source": "hybrid",
                        "model": "local",
                        "api_base": endpoint[0],
                        "openrouter_model": "vendor/cloud",
                        "hybrid_cloud_text": True,
                    }
                }
            }
        ),
        encoding="utf-8",
    )
    target = urlsplit(endpoint[0])
    connection = http.client.HTTPConnection
    monkeypatch.setattr(
        "core.brain.local_http.http.client.HTTPSConnection",
        lambda host, timeout: connection(target.hostname, target.port, timeout=timeout),
    )
    monkeypatch.setattr(win32gui, "GetForegroundWindow", lambda: 17)
    monkeypatch.setattr(win32gui, "GetClassName", lambda handle: "QtWindow")
    monkeypatch.setattr(win32gui, "GetWindowText", lambda handle: "Форма")

    class Desktop:
        """Моделирует дерево, которое в обычном запуске выдаёт UI Automation."""

        def inspect_window_elements(self, **kwargs: object) -> list[dict[str, str]]:
            names = ["Итог окна", *(f"Поле {index}" for index in range(20))]
            return [{"name": name, "control_type": "TextControl"} for name in names]

    app = QApplication.instance() or QApplication([])
    commander = GupkaCommanderApp(
        app=app,
        enable_voice=False,
        enable_hotkey=False,
        enable_tray=False,
        enable_llm_autostart=False,
        uia_manager=Desktop(),
    )
    try:
        commander.memory_manager.set_fact("секрет", "личная память")
        command = "Проверь, что показывает активное окно. Проверка маршрута"
        reply = commander.execute_command(command)
        assert "Итог окна" in reply
        assert endpoint[1]
        assert endpoint[1][0]["model"] == "vendor/cloud"
        tools = {item["function"]["name"] for item in endpoint[1][0]["tools"]}
        assert "finish_task" in tools and "run_command" not in tools
        assert "личная память" not in json.dumps(endpoint[1], ensure_ascii=False)
    finally:
        commander.shutdown()
