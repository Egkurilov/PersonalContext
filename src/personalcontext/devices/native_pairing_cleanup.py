"""Discard an undisclosed native code and temporary session on failure."""

import sqlite3
import time

from personalcontext.audit.record import record_audit
from personalcontext.devices.scopes import digest_token


def discard_native(connection: sqlite3.Connection, token: object, code: object = None) -> None:
    session_hash, code_hash = digest_token(token), digest_token(code)
    if session_hash is None:
        raise ValueError("Invalid native session")
    connection.execute("BEGIN IMMEDIATE")
    if code_hash is not None:
        connection.execute("DELETE FROM pairing_codes WHERE code_hash=?", (code_hash,))
    deleted = connection.execute("DELETE FROM owner_sessions WHERE token_hash=?", (session_hash,)).rowcount
    if deleted:
        record_audit(connection, "owner_logout", "owner", int(time.time()))


def discard_unshown_code(connection: sqlite3.Connection, code: object) -> None:
    code_hash = digest_token(code)
    if code_hash is None:
        raise ValueError("Invalid native pairing code")
    connection.execute("BEGIN IMMEDIATE")
    connection.execute("DELETE FROM pairing_codes WHERE code_hash=?", (code_hash,))
