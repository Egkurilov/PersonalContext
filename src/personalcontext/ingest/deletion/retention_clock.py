"""Remember the last observed expiry time, including across process restarts."""

import sqlite3

_KEY = "retention.clock.v1"
_MAX = 2**53 - 1


def observe_retention_time(connection: sqlite3.Connection, now: int) -> None:
    """Commit the observation before markers are written or rows removed."""
    if connection.in_transaction or type(now) is not int or not 0 <= now <= _MAX:
        raise ValueError("Retention clock unavailable")
    try:
        connection.execute("BEGIN IMMEDIATE")
        row = connection.execute("SELECT value FROM app_metadata WHERE key=?", (_KEY,)).fetchone()
        if row is not None:
            value = row[0]
            if (not isinstance(value, str) or not value.isascii() or not value.isdecimal() or len(value) > 16
                    or str(int(value)) != value or int(value) > _MAX or now < int(value)):
                raise ValueError("Retention clock unavailable")
        connection.execute("INSERT INTO app_metadata(key,value) VALUES (?,?) "
                           "ON CONFLICT(key) DO UPDATE SET value=excluded.value", (_KEY, str(now)))
        connection.commit()
    except BaseException:
        connection.rollback()
        raise
