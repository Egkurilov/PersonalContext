"""Bounded owner authorization for the read-only capacity status."""

import sqlite3
import time

from personalcontext.auth.owner_sessions import session_active


def authorize_capacity(db: sqlite3.Connection, *, token: object, minimum: int = 0) -> bool:
    now = int(time.time())
    db.execute("BEGIN IMMEDIATE")
    return now >= minimum and session_active(db, token, now)
