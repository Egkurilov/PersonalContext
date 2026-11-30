"""Scan an authenticated SQLite snapshot without occupying the writer."""

import sqlite3
import threading
import time
from contextlib import closing
from dataclasses import dataclass, field
from pathlib import Path

from personalcontext.auth.owner_sessions import _session
from personalcontext.ingest.deletion.gate import DeletionGate
from personalcontext.ingest.deletion.view import DeletionView
from personalcontext.jobs.status_counts import _ELIGIBLE, STATES
from personalcontext.jobs.status_visibility import Visibility, load_visibility

_SLOT = threading.BoundedSemaphore(1)
_SCAN_SECONDS = 180


@dataclass(frozen=True, repr=False)
class StatusSnapshot:
    started: int
    counts: dict[str, int] = field(repr=False)
    expiry: int | None = field(repr=False)
    visibility: Visibility = field(repr=False)
    journal: DeletionView = field(repr=False)


def scan(path: Path, token: object, now: int, gate: DeletionGate) -> StatusSnapshot | None:
    if not _SLOT.acquire(blocking=False):
        raise RuntimeError("Status reader busy")
    try:
        deadline = time.monotonic() + _SCAN_SECONDS
        with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=5)) as connection:
            connection.set_progress_handler(lambda: int(time.monotonic() >= deadline), 10000)
            with gate.hold():
                connection.execute("BEGIN")
                if _session(connection, token, now, touch=False) is None:
                    return None
                gate.require_binding(connection)
                visibility = load_visibility(connection)
                journal = gate.snapshot()
            counts = dict.fromkeys(STATES, 0)
            earliest: int | None = None
            rows = connection.execute("SELECT e.event_id,e.source_id,e.source_event_key,e.kind,s.kind,e.payload_json,"
                                      "j.status,e.expires_at" + _ELIGIBLE, (now,))
            for event, source, source_key, kind, source_kind, payload, state, expiry in rows:
                if time.monotonic() >= deadline:
                    raise RuntimeError("Status reader timed out")
                if visibility.allows(source, kind, source_kind, payload) and not journal.blocks(event, source, source_key):
                    counts[state] += 1
                    earliest = expiry if earliest is None else min(earliest, expiry)
            return StatusSnapshot(now, counts, earliest, visibility, journal)
    finally:
        _SLOT.release()
