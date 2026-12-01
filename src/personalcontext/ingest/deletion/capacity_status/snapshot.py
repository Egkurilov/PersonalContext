"""Read an owner-authorized capacity snapshot outside the writer thread."""

import sqlite3
import time
from contextlib import closing
from pathlib import Path
from typing import Literal, TypedDict

from personalcontext.auth.owner_sessions import _session
from personalcontext.ingest.deletion.binding import _BINDING
from personalcontext.ingest.deletion.gate import DeletionGate


class CapacitySnapshot(TypedDict):
    state: Literal["unconfigured", "available", "full"]
    remaining: int | None
    observed_at: int


def scan(path: Path, token: object, gate: DeletionGate) -> CapacitySnapshot | None:
    deadline = time.monotonic() + 180
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=5)) as db:
        db.set_progress_handler(lambda: int(time.monotonic() >= deadline), 10000)
        started = int(time.time())
        db.execute("BEGIN")
        if _session(db, token, started, touch=False) is None:
            return None
        binding = db.execute("SELECT value FROM app_metadata WHERE key=?", (_BINDING,)).fetchone()
        if binding is None:
            return {"state": "unconfigured", "remaining": None, "observed_at": started}
        db.rollback()
        with gate.hold():
            db.execute("BEGIN")
            now = int(time.time())
            if now < started or _session(db, token, now, touch=False) is None:
                return None
            gate.require_binding(db)
            remaining = gate.available_slots(db)
            finished = int(time.time())
            if finished < now or _session(db, token, finished, touch=False) is None:
                return None
        return {"state": "full" if remaining == 0 else "available", "remaining": remaining, "observed_at": finished}
