"""Read-only session authorization for the immediate pause switch."""

import hmac
import sqlite3

from personalcontext.auth.owner_sessions import _digest, _session


def authorize_snapshot(connection: sqlite3.Connection, token: object, csrf: object, now: int) -> bool:
    """Mutations must still reauthorize against the serialized writer."""
    if not connection.in_transaction:
        return False
    expected, actual = _session(connection, token, now, touch=False), _digest(csrf)
    return expected is not None and actual is not None and hmac.compare_digest(expected, actual)
