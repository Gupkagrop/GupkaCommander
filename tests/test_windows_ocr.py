"""Проверки координат и неоднозначных надписей в подсказке OCR."""

from core.vision.windows_ocr import _format_lines


def test_ocr_landmarks_use_frame_scale_and_drop_ambiguous_labels() -> None:
    result = _format_lines({
        "width": 801,
        "height": 401,
        "lines": [
            {"text": "Сохранить", "x": 400, "y": 100},
            {"text": "Открыть", "x": 100, "y": 100},
            {"text": " открыть ", "x": 200, "y": 200},
            {"text": "За пределами", "x": 900, "y": 100},
        ],
    })
    assert result == '"Сохранить": (500, 250)'
