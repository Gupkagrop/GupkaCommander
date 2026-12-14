import threading

from core.os_controller import WindowIdentity


class TaskPause:
    """Сигнал паузы отдельной задачи."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._requested = False
        self._revision = 0
        self._target: WindowIdentity | None = None

    def toggle(self) -> bool:
        with self._lock:
            self._requested = not self._requested
            self._revision += 1
            return self._requested

    def resume(self) -> None:
        with self._lock:
            if self._requested:
                self._requested = False
                self._revision += 1

    def snapshot(self) -> tuple[bool, int]:
        with self._lock:
            return self._requested, self._revision

    @property
    def requested(self) -> bool:
        return self.snapshot()[0]

    def capture_target(self, identity: WindowIdentity | None) -> None:
        with self._lock:
            self._target = identity

    @property
    def target(self) -> WindowIdentity | None:
        with self._lock:
            return self._target
