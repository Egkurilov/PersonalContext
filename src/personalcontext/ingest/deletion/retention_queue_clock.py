"""Track observed clock movement across one scheduled retention pass."""

from collections.abc import Callable

from personalcontext.ingest.deletion.retention_clock import (
    _MAX,
    _TOLERANCE,
    RetentionClockError,
)


class RetentionPassClock:
    def __init__(self, wall: Callable[[], int], monotonic: Callable[[], int]) -> None:
        self.wall, self.monotonic = wall, monotonic
        first_wall, first_mono = wall(), monotonic()
        if any(type(value) is not int or not 0 <= value <= _MAX for value in (first_wall, first_mono)):
            raise RetentionClockError("Retention clock unavailable")
        self.anchor_wall = self.last_wall = first_wall
        self.anchor_mono = self.last_mono = first_mono

    def check(self) -> int:
        wall, mono = self.wall(), self.monotonic()
        if (any(type(value) is not int or not 0 <= value <= _MAX for value in (wall, mono))
                or wall < self.last_wall or mono < self.last_mono
                or wall - self.anchor_wall > mono - self.anchor_mono + _TOLERANCE):
            raise RetentionClockError("Retention clock unavailable")
        self.last_wall, self.last_mono = wall, mono
        return wall
