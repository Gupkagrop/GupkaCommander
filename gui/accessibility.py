"""Настройки доступности Windows, используемые виджетами приложения."""

import ctypes
import sys
from ctypes import wintypes


def animations_enabled() -> bool:
    """Читает системный параметр Windows «Эффекты анимации»."""
    if sys.platform != "win32":
        return True
    enabled = wintypes.BOOL()
    get_client_area_animation = 0x1042
    try:
        ok = ctypes.windll.user32.SystemParametersInfoW(
            get_client_area_animation, 0, ctypes.byref(enabled), 0
        )
        return bool(enabled.value) if ok else True
    except OSError:
        return True
