"""Bound payload-free retry-denial audit entries across process restarts."""

import sqlite3

from personalcontext.audit.record import record_audit

_KEY = "audit.job_retry.denied_at"
_MAX = 2**53 - 1
_INTERVAL = 60


def record_retry_denial(connection: sqlite3.Connection, now: int) -> bool:
    if type(now) is not int or not 0 <= now <= _MAX:
        raise ValueError("Invalid audit clock")
    connection.execute("BEGIN IMMEDIATE")
    row = connection.execute("SELECT value FROM app_metadata WHERE key=?", (_KEY,)).fetchone()
    if row is not None:
        value = row[0]
        if not isinstance(value, str) or not value.isascii() or not value.isdecimal() or len(value) > 16:
            raise ValueError("Invalid audit watermark")
        previous = int(value)
        if previous > _MAX or str(previous) != value:
            raise ValueError("Invalid audit watermark")
        if now < previous or now - previous < _INTERVAL:
            return False
    record_audit(connection, "job_retry", "anonymous", now, status="denied")
    connection.execute("INSERT INTO app_metadata(key,value) VALUES (?,?) "
                       "ON CONFLICT(key) DO UPDATE SET value=excluded.value", (_KEY, str(now)))
    return True
