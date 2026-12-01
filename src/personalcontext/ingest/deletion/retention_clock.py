"""Remember the last observed expiry time, including across process restarts."""

import sqlite3
import time
from collections.abc import Callable

_KEY = "retention.clock.v1"
_WALL_ANCHOR = "retention.anchor.wall.v1"
_MONO_ANCHOR = "retention.anchor.monotonic.v1"
_MONO_LAST = "retention.monotonic.v1"
_MAX = 2**53 - 1
_TOLERANCE = 5


class RetentionClockError(ValueError):
    """The retained clock state cannot safely authorize expiry."""


def _monotonic_seconds() -> int:
    return time.monotonic_ns() // 1_000_000_000


def _read(connection: sqlite3.Connection, key: str) -> int | None:
    row = connection.execute("SELECT value FROM app_metadata WHERE key=?", (key,)).fetchone()
    if row is None:
        return None
    value = row[0]
    if (not isinstance(value, str) or not value.isascii() or not value.isdecimal() or len(value) > 16
            or str(int(value)) != value or int(value) > _MAX):
        raise RetentionClockError("Retention clock unavailable")
    return int(value)


def observe_retention_time(connection: sqlite3.Connection, now: int, *,
                           clock_guard: Callable[[], int] | None = None) -> int:
    """Commit the observation before markers are written or rows removed."""
    if connection.in_transaction or type(now) is not int or not 0 <= now <= _MAX:
        raise RetentionClockError("Retention clock unavailable")
    try:
        monotonic = _monotonic_seconds()
        if type(monotonic) is not int or not 0 <= monotonic <= _MAX:
            raise RetentionClockError("Retention clock unavailable")
        connection.execute("BEGIN IMMEDIATE")
        if clock_guard is not None:
            clock_guard()
        previous = _read(connection, _KEY)
        wall_anchor, mono_anchor = _read(connection, _WALL_ANCHOR), _read(connection, _MONO_ANCHOR)
        mono_last = _read(connection, _MONO_LAST)
        if (previous is not None and now < previous) or ((wall_anchor is None) != (mono_anchor is None)):
            raise RetentionClockError("Retention clock unavailable")
        if (wall_anchor is None) != (mono_last is None):
            raise RetentionClockError("Retention clock unavailable")
        if wall_anchor is not None and (previous is None or wall_anchor > previous):
            raise RetentionClockError("Retention clock unavailable")
        if wall_anchor is None:
            if previous is not None and now - previous > _TOLERANCE:
                raise RetentionClockError("Retention clock unavailable")
            wall_anchor, mono_anchor = now, monotonic
            connection.executemany("INSERT INTO app_metadata(key,value) VALUES (?,?)",
                                   [(_WALL_ANCHOR, str(wall_anchor)), (_MONO_ANCHOR, str(mono_anchor))])
            mono_last = monotonic
        assert mono_anchor is not None
        assert mono_last is not None
        if (mono_last < mono_anchor or monotonic < mono_last
                or now - wall_anchor > monotonic - mono_anchor + _TOLERANCE):
            raise RetentionClockError("Retention clock unavailable")
        connection.execute("INSERT INTO app_metadata(key,value) VALUES (?,?) "
                           "ON CONFLICT(key) DO UPDATE SET value=excluded.value", (_KEY, str(now)))
        connection.execute("INSERT INTO app_metadata(key,value) VALUES (?,?) "
                           "ON CONFLICT(key) DO UPDATE SET value=excluded.value", (_MONO_LAST, str(monotonic)))
        connection.commit()
        return monotonic
    except BaseException:
        connection.rollback()
        raise
