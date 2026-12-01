"""Persist audit-cleanup time together with the cleanup transaction."""

import sqlite3

_KEY = "audit.retention.clock.v1"
_MAX = 2**53 - 1


def validate_cleanup_time(connection: sqlite3.Connection, now: int) -> None:
    if not connection.in_transaction or type(now) is not int or not 0 <= now <= _MAX:
        raise ValueError("Invalid audit clock")
    row = connection.execute("SELECT value FROM app_metadata WHERE key=?", (_KEY,)).fetchone()
    if row is not None:
        value = row[0]
        if (not isinstance(value, str) or not value.isascii() or not value.isdecimal() or len(value) > 16
                or str(int(value)) != value or int(value) > _MAX or now < int(value)):
            raise ValueError("Invalid audit clock")


def observe_cleanup_time(connection: sqlite3.Connection, now: int) -> None:
    validate_cleanup_time(connection, now)
    connection.execute("INSERT INTO app_metadata(key,value) VALUES (?,?) "
                       "ON CONFLICT(key) DO UPDATE SET value=excluded.value", (_KEY, str(now)))
