"""Read owner policy in a writer transaction restricted to session updates."""

import sqlite3
import time

from personalcontext.auth.owner_sessions import session_active
from personalcontext.privacy.capture_policy import CapturePolicy
from personalcontext.privacy.policy_store import load_policy


def policy_snapshot(connection: sqlite3.Connection, *, token: object) -> tuple[bool, CapturePolicy | None]:
    connection.execute("BEGIN IMMEDIATE")
    if not session_active(connection, token, int(time.time())):
        return False, None
    return True, load_policy(connection)
