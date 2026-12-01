"""Keep status admission until the task and its actual operations finish."""

import threading
from concurrent.futures import Future
from typing import Any


class StatusFlight:
    def __init__(self, slot: threading.BoundedSemaphore) -> None:
        self._slot = slot
        self._lock = threading.Lock()
        self._pending = 0
        self._finished = False

    def track(self, future: Future[Any]) -> None:
        with self._lock:
            if self._finished:
                raise RuntimeError("Status operation already finished")
            self._pending += 1
        future.add_done_callback(self._settled)

    def _settled(self, _future: Future[Any]) -> None:
        with self._lock:
            self._pending -= 1
            if self._finished and self._pending == 0:
                self._slot.release()

    def finish(self) -> None:
        with self._lock:
            if self._finished:
                raise RuntimeError("Status operation already finished")
            self._finished = True
            if self._pending == 0:
                self._slot.release()
