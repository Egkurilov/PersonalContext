"""Revoke only the authenticated, origin-bound extension device itself."""

import sqlite3

from personalcontext.audit.record import record_audit
from personalcontext.devices.extension_origin import valid_origin
from personalcontext.devices.revoke_retry import already_revoked
from personalcontext.devices.scopes import CONFIG, HEARTBEAT, INGEST, authorize_device


def revoke_self(connection: sqlite3.Connection, token: object, device_id: object, origin: object, now: int) -> bool:
    if connection.in_transaction or not valid_origin(origin) or type(now) is not int or not 0 <= now <= 2**53 - 1:
        return False
    connection.execute("BEGIN IMMEDIATE")
    if already_revoked(connection, token, device_id, origin, now):
        return True
    if not any(authorize_device(connection, token, device_id, scope, origin) for scope in (INGEST, HEARTBEAT, CONFIG)):
        return False
    changed = connection.execute("UPDATE devices SET revoked_at=? WHERE device_id=? AND revoked_at IS NULL AND created_at<=?",
                                 (now, device_id, now)).rowcount == 1
    if changed:
        record_audit(connection, "device_revoke", "device", now)
    return changed
