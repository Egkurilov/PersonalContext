"""Count only live event jobs not suppressed by the bound deletion journal."""

import sqlite3

from personalcontext.auth.owner_sessions import session_active
from personalcontext.ingest.deletion.gate import DeletionGate
from personalcontext.jobs.status_clock import observe_status_time

STATES = ("pending", "running", "done", "failed")
_ELIGIBLE = (" FROM jobs j JOIN events e ON e.job_key=j.idempotency_key "
             "WHERE j.kind='event.normalize.v1' AND e.expires_at>? "
             "AND j.status IN ('pending','running','done','failed')")


def authorize_and_empty(connection: sqlite3.Connection, token: object, now: int) -> tuple[bool, bool]:
    """Authenticate before checking the journal; an empty result reveals no event."""
    connection.execute("BEGIN IMMEDIATE")
    if not session_active(connection, token, now):
        return False, False
    if connection.execute("SELECT 1" + _ELIGIBLE + " LIMIT 1", (now,)).fetchone() is not None:
        return True, False
    observe_status_time(connection, now)
    return True, True


def count_unmarked(connection: sqlite3.Connection, token: object, now: int,
                   gate: DeletionGate) -> dict[str, int] | None:
    """Reauthorize and count while the journal and writer transaction are held."""
    with gate.hold():
        connection.execute("BEGIN IMMEDIATE")
        if not session_active(connection, token, now):
            return None
        gate.require_binding(connection)
        observe_status_time(connection, now)
        counts = dict.fromkeys(STATES, 0)
        if not gate.has_markers():
            rows = connection.execute("SELECT j.status,count(*)" + _ELIGIBLE + " GROUP BY j.status", (now,))
            for state, count in rows:
                counts[state] = count
            return counts
        rows = connection.execute("SELECT e.event_id,e.source_id,e.source_event_key,j.status" + _ELIGIBLE, (now,))
        for event_id, source_id, source_key, state in rows:
            if not gate.blocks_identity(event_id, source_id, source_key):
                counts[state] += 1
        return counts
