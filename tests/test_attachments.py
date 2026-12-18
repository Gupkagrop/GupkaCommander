import base64

import pytest

from core.brain.attachments import AttachmentError, load_attachment, model_supports_attachment


@pytest.mark.parametrize(
    "name,content,kind",
    [
        ("image.png", b"png", "image_url"),
        ("image.jpeg", b"jpeg", "image_url"),
        ("record.wav", b"wav", "input_audio"),
        ("record.mp3", b"mp3", "input_audio"),
        ("document.pdf", b"%PDF-", "file"),
        ("text.txt", "привет".encode(), "text"),
    ],
)
def test_serialization(tmp_path, name, content, kind):
    path = tmp_path / name
    path.write_bytes(content)
    part = load_attachment(path).to_openrouter_part()
    assert part["type"] == kind
    if kind == "input_audio":
        assert base64.b64decode(part["input_audio"]["data"]) == content
        assert part["input_audio"]["format"] == path.suffix[1:]
    if kind == "file":
        assert base64.b64decode(part["file"]["file_data"].split(",", 1)[1]) == content
    if kind == "text":
        assert part["text"] == "привет"


def test_limits_and_unknown_formats(tmp_path, monkeypatch):
    monkeypatch.setattr("core.brain.attachments.MAX_ATTACHMENT_BYTES", 3)
    path = tmp_path / "x.txt"
    path.write_bytes(b"1234")
    with pytest.raises(AttachmentError):
        load_attachment(path)
    path.write_bytes(b"\xff")
    with pytest.raises(AttachmentError):
        load_attachment(path)
    with pytest.raises(AttachmentError):
        load_attachment(tmp_path / "x.exe")


def test_capability_is_unknown_when_catalog_incomplete(tmp_path):
    path = tmp_path / "x.wav"
    path.write_bytes(b"sound")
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


def test_catalog_cache_and_unknown_model(tmp_path, monkeypatch):
    import io

    import core.brain.attachments as module

    class Opener:
        calls = 0

        def open(self, url, timeout):
            assert url == "https://openrouter.ai/api/v1/models"
            assert timeout == 8
            self.calls += 1
            return io.BytesIO(
                b'{"data":[{"id":"model","architecture":{"input_modalities":["audio"]}}]}'
            )

    opener = Opener()
    monkeypatch.setattr(module, "_catalog", None)
    monkeypatch.setattr(module, "build_opener", lambda *_: opener)
    path = tmp_path / "x.wav"
    path.write_bytes(b"sound")
    attachment = load_attachment(path)
    assert module.openrouter_supports_attachment("model", attachment) is True
    assert module.openrouter_supports_attachment("missing", attachment) is None
    assert opener.calls == 1
