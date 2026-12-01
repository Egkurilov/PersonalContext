"""Process-keyed comparison of a selected stored event and optional content."""

import hmac
import secrets
import sqlite3

_KEY = secrets.token_bytes(32)
_MAX_VALUE_BYTES = 1_048_576
_MAX_ROW_BYTES = 1_200_000


def fingerprint(connection: sqlite3.Connection, event_id: str) -> bytes | None:
    previous_limit = connection.getlimit(sqlite3.SQLITE_LIMIT_LENGTH)
    try:
        connection.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, min(previous_limit, _MAX_ROW_BYTES))
        row = connection.execute("SELECT e.*,c.* FROM events e LEFT JOIN contents c ON c.event_id=e.event_id "
                                 "WHERE e.event_id=?", (event_id,)).fetchone()
    finally:
        connection.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, previous_limit)
    if row is None:
        return None
    digest = hmac.new(_KEY, digestmod="sha256")
    for value in row:
        if value is None:
            kind, data = b"n", b""
        elif type(value) is int:
            kind, data = b"i", str(value).encode("ascii")
        elif type(value) is str:
            try:
                kind, data = b"s", value.encode("utf-8")
            except UnicodeError:
                raise ValueError("Snapshot unavailable") from None
        elif type(value) is bytes:
            kind, data = b"b", value
        else:
            raise ValueError("Snapshot unavailable")
        if len(data) > _MAX_VALUE_BYTES:
            raise ValueError("Snapshot unavailable")
        digest.update(kind + len(data).to_bytes(4, "big"))
        digest.update(data)
    return digest.digest()
