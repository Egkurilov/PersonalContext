"""Count only live event jobs not suppressed by the bound deletion journal."""

import sqlite3
import time
from typing import TYPE_CHECKING, Literal

from personalcontext.auth.owner_sessions import session_active
from personalcontext.ingest.deletion.gate import DeletionGate
from personalcontext.jobs.status_clock import observe_status_time
from personalcontext.jobs.status_visibility import load_visibility

if TYPE_CHECKING:
    from personalcontext.jobs.status_snapshot import StatusSnapshot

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


def finish_snapshot(connection: sqlite3.Connection, token: object, now: int, gate: DeletionGate,
                    snapshot: "StatusSnapshot") -> dict[str, int] | Literal["expired"] | None:
    """Reauthorize and validate the snapshot against current privacy state."""
    with gate.hold():
        connection.execute("BEGIN IMMEDIATE")
        if not session_active(connection, token, now):
            return None
        gate.require_binding(connection)
        observe_status_time(connection, snapshot.started)
        observe_status_time(connection, now)
        if gate.snapshot().checkpoint != snapshot.journal.checkpoint or load_visibility(connection) != snapshot.visibility:
            return "expired"
        finished = int(time.time())
        observe_status_time(connection, finished)
        if not session_active(connection, token, finished):
            return None
        if snapshot.expiry is not None and finished >= snapshot.expiry:
            return "expired"
        return snapshot.counts
