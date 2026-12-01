"""Process-local fail-closed stop switch with stale-resume protection."""

import math
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager


class CaptureLatch:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._commit_lock = threading.Lock()
        self._paused = True
        self._generation = 0
        self._draining = False
        self._recovery_token: int | None = None
        self._completed_recovery: int | None = None
        self._clock_wall: float | None = None
        self._clock_mono: float | None = None
        self._clock_high: float | None = None

    def observe_time(self, wall: object) -> bool:
        """Reject observed rollback and excessive wall/monotonic divergence."""
        mono = time.monotonic()
        with self._lock:
            try:
                valid = (isinstance(wall, (int, float)) and not isinstance(wall, bool)
                         and math.isfinite(wall) and wall >= 0 and math.isfinite(mono))
            except (OverflowError, ValueError):
                valid = False
            if valid:
                assert isinstance(wall, (int, float))
                if self._clock_high is not None and wall < self._clock_high - 2:
                    valid = False
                if (self._clock_wall is not None and self._clock_mono is not None
                        and (mono < self._clock_mono or wall + 2 < self._clock_wall + mono - self._clock_mono)):
                    valid = False
            if not valid:
                self._paused = True
                self._generation += 1
                self._draining = True
                return False
            assert isinstance(wall, (int, float))
            if self._clock_wall is None:
                self._clock_wall, self._clock_mono = float(wall), mono
            self._clock_high = max(float(wall), self._clock_high or 0)
            return True

    def pause(self) -> None:
        with self._lock:
            self._paused = True
            self._generation += 1
            self._draining = True

    def require_recovery(self) -> int:
        """Block resumption until the matching protected recovery succeeds."""
        with self._lock:
            self._paused, self._draining = True, True
            self._generation += 1
            self._recovery_token = self._generation
            return self._generation

    def recovery_completed(self, token: int) -> bool:
        with self._lock:
            if type(token) is not int or self._recovery_token is None or token != self._recovery_token:
                return False
            self._recovery_token = None
            self._completed_recovery = token
            return True

    def recovery_ready(self, generation: int) -> bool:
        with self._lock:
            return (type(generation) is int and self._paused and not self._draining and self._recovery_token is None
                    and self._generation == generation == self._completed_recovery)

    def generation(self) -> int:
        with self._lock:
            return self._generation

    def resume_if_unchanged(self, generation: int) -> bool:
        with self._lock:
            if (type(generation) is not int or generation != self._generation or self._draining
                    or self._recovery_token is not None):
                return False
            self._paused = False
            return True

    def is_paused(self) -> bool:
        with self._lock:
            return self._paused

    def ticket(self) -> int | None:
        with self._lock:
            return None if self._paused else self._generation

    def allows(self, ticket: object) -> bool:
        with self._lock:
            return type(ticket) is int and not self._paused and ticket == self._generation

    @contextmanager
    def commit_window(self) -> Iterator[None]:
        with self._commit_lock:
            yield

    def drain(self, timeout: float | None = None) -> bool:
        with self._lock:
            generation = self._generation
        acquired = self._commit_lock.acquire() if timeout is None else self._commit_lock.acquire(timeout=timeout)
        if not acquired:
            return False
        try:
            with self._lock:
                if self._generation != generation:
                    return False
                self._draining = False
                return True
        finally:
            self._commit_lock.release()
