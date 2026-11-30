"""Регрессии подтверждения результата по данным интерфейса Windows."""

from core.agent.goal_verification import driver_status
from core.agent.react_loop import ReActEngine
from core.vision.monitor_manager import MonitorInfo
from core.vision.screen_capture import ScreenFrame


def test_current_driver_from_russian_nvidia_app() -> None:
    installed = "Установлено - Драйвер GeForce Game Ready Версия: 621.40"
    labels = ["Драйверы", "Обновлено", installed, "Переустановить"]
    result = driver_status(labels)
    assert result is not None
    assert result.kind == "driver"
    assert "621.40" in result.detail
    assert driver_status(["Обновлено", "Драйверы"]) is None


def test_window_crop_preserves_click_coordinates_on_secondary_monitor() -> None:
    frame = ScreenFrame(4, 4, bytes(range(48)), monitor_index=2, left=-4, top=0)
    region = MonitorInfo(index=2, left=-3, top=1, width=2, height=2)
    cropped = frame.crop(region)
    assert cropped.rect == (-3, 1, 2, 2)
    assert cropped.rgb == bytes([15, 16, 17, 18, 19, 20, 27, 28, 29, 30, 31, 32])
    assert ReActEngine._resolve_screen_click({"x": 1000, "y": 1000}, region) == {
        "x": -2,
        "y": 2,
        "normalized": False,
        "monitor_index": 2,
    }
