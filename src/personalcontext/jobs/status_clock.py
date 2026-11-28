"""Persist the latest wall time observed by the event-job status endpoint."""

import sqlite3

_KEY = "jobs.status.clock.v1"
_MAX = 2**53 - 1


class StatusClockError(ValueError):
    """The observed clock moved backwards or its persisted state is invalid."""


def observe_status_time(connection: sqlite3.Connection, now: int) -> None:
    if not connection.in_transaction or type(now) is not int or not 0 <= now <= _MAX:
        raise StatusClockError("Status clock unavailable")
    row = connection.execute("SELECT value FROM app_metadata WHERE key=?", (_KEY,)).fetchone()
    if row is not None:
        value = row[0]
        if (not isinstance(value, str) or not value.isascii() or not value.isdecimal() or len(value) > 16
                or str(int(value)) != value or int(value) > _MAX or now < int(value)):
            raise StatusClockError("Status clock unavailable")
    connection.execute("INSERT INTO app_metadata(key,value) VALUES (?,?) "
                       "ON CONFLICT(key) DO UPDATE SET value=excluded.value", (_KEY, str(now)))
