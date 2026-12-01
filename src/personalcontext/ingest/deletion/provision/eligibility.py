"""Owner-authorized preliminary checks for journal provisioning."""

import sqlite3
import time
from pathlib import Path
from typing import Literal

from personalcontext.auth.owner_sessions import session_active
from personalcontext.ingest.deletion.binding import empty_profile

DatabaseState = Literal["ready", "not_fresh", "nonempty"]


def eligibility_snapshot(connection: sqlite3.Connection, *, token: object, fresh: bool) -> tuple[bool, DatabaseState]:
    connection.execute("BEGIN IMMEDIATE")
    if not session_active(connection, token, int(time.time())):
        return False, "not_fresh"
    if not fresh:
        return True, "not_fresh"
    return True, "ready" if empty_profile(connection) else "nonempty"


def directory_state(root: Path) -> Literal["ready", "occupied"]:
    if not isinstance(root, Path) or not root.is_absolute() or root.name != "deletion":
        raise ValueError("Journal eligibility unavailable")
    try:
        root.lstat()
    except FileNotFoundError:
        return "ready"
    return "occupied"
