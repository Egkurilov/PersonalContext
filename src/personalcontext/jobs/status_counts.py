"""Count only live event jobs not suppressed by the bound deletion journal."""

import sqlite3
import time
from typing import Literal

from personalcontext.auth.owner_sessions import session_active
from personalcontext.ingest.deletion.gate import DeletionGate
from personalcontext.jobs.status_clock import observe_status_time
from personalcontext.jobs.status_visibility import load_visibility

STATES = ("pending", "running", "done", "failed")
_ELIGIBLE = (" FROM jobs j JOIN events e ON e.job_key=j.idempotency_key "
             "LEFT JOIN sources s ON s.source_id=e.source_id AND s.device_id=e.device_id "
             "WHERE j.kind='event.normalize.v1' AND e.expires_at>? "
             "AND j.status IN ('pending','running','done','failed')")


def authorize_and_empty(connection: sqlite3.Connection, token: object, now: int) -> tuple[bool, bool]:
    """Authenticate before checking the journal; an empty result reveals no event."""
    connection.execute("BEGIN IMMEDIATE")
    if not session_active(connection, token, now):
        return False, False
    if connection.execute("SELECT 1" + _ELIGIBLE + " LIMIT 1", (now,)).fetchone() is not None:
        return True, False
    load_visibility(connection)
    observe_status_time(connection, now)
    return True, True


def count_unmarked(connection: sqlite3.Connection, token: object, now: int,
                   gate: DeletionGate) -> dict[str, int] | Literal["expired"] | None:
    """Reauthorize and count while the journal and writer transaction are held."""
    with gate.hold():
        connection.execute("BEGIN IMMEDIATE")
        if not session_active(connection, token, now):
            return None
        gate.require_binding(connection)
        observe_status_time(connection, now)
        visibility = load_visibility(connection)
        counts = dict.fromkeys(STATES, 0)
        earliest_expiry: int | None = None
        markers = gate.has_markers()
        rows = connection.execute("SELECT e.event_id,e.source_id,e.source_event_key,e.kind,s.kind,e.payload_json,j.status,e.expires_at"
                                  + _ELIGIBLE, (now,))
        for event_id, source_id, source_key, kind, source_kind, payload, state, expiry in rows:
            if (visibility.allows(source_id, kind, source_kind, payload)
                    and (not markers or not gate.blocks_identity(event_id, source_id, source_key))):
                counts[state] += 1
                earliest_expiry = expiry if earliest_expiry is None else min(earliest_expiry, expiry)
        finished = int(time.time())
        observe_status_time(connection, finished)
        if not session_active(connection, token, finished):
            return None
        if earliest_expiry is not None and finished >= earliest_expiry:
            return "expired"
        return counts
