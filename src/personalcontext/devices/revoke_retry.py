"""Recognize a revoked credential solely to confirm its own revocation."""

import sqlite3

from personalcontext.devices.extension_origin import device_origin_matches, valid_origin
from personalcontext.devices.scopes import digest_token, valid_device_id


def already_revoked(connection: sqlite3.Connection, token: object, device_id: object, origin: object, now: int) -> bool:
    digest = digest_token(token)
    if digest is None or not valid_device_id(device_id) or not valid_origin(origin):
        return False
    row = connection.execute("SELECT scope_mask,created_at,last_seen,revoked_at FROM devices WHERE device_id=? AND token_hash=?",
                             (device_id, digest)).fetchone()
    if row is None:
        return False
    scope, created, last, revoked = row
    return bool(type(scope) is int and 1 <= scope <= 7 and type(created) is int and 0 <= created <= 2**53 - 300
                and (last is None or (type(last) is int and created <= last <= 2**53 - 300))
                and type(revoked) is int and created <= revoked <= now
                and device_origin_matches(connection, device_id, origin))
