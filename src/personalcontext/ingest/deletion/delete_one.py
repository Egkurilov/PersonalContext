"""Internal single-event deletion; not exposed to HTTP or real collectors."""

import sqlite3
from pathlib import Path

from personalcontext.auth.owner_sessions import authorize_mutation
from personalcontext.ingest.deletion.binding import _BINDING, _GENERATION
from personalcontext.ingest.deletion.reconcile import _reconcile_locked
from personalcontext.ingest.deletion.schema_guard import supported_tables
from personalcontext.ingest.deletion.store import _append_locked
from personalcontext.ingest.deletion.store_guard import protected_store
from personalcontext.privacy.runtime.latch import CaptureLatch


def delete_one(connection: sqlite3.Connection, *, root: Path, latch: CaptureLatch, token: object,
               csrf: object, event_id: object, now: int) -> bool:
    """On the single writer: authenticate, pause, mark durably, then reconcile."""
    if (connection.in_transaction or connection.execute("PRAGMA foreign_keys").fetchone() != (1,)
            or not isinstance(event_id, str) or len(event_id) != 36):
        return False
    connection.execute("BEGIN IMMEDIATE")
    try:
        if (not authorize_mutation(connection, token, csrf, now)
                or connection.execute("SELECT version_num FROM alembic_version").fetchall() != [("0019",)]
                or not supported_tables(connection)):
            return False
        generation = connection.execute("SELECT value FROM app_metadata WHERE key=?", (_BINDING,)).fetchone()
        row = connection.execute("SELECT e.source_id,e.source_event_key,e.job_key,j.kind,j.status "
                                 "FROM events e LEFT JOIN jobs j ON j.idempotency_key=e.job_key WHERE e.event_id=?",
                                 (event_id,)).fetchone()
        if (generation is None or not isinstance(generation[0], str) or _GENERATION.fullmatch(generation[0]) is None
                or row is None or row[2] != "event:" + event_id or row[3] != "event.normalize.v1"
                or row[4] not in ("pending", "done", "failed")):
            return False
    finally:
        connection.rollback()
    recovery = latch.require_recovery()
    if not latch.drain(10):
        raise RuntimeError("Deletion pause unavailable")
    with protected_store(root):
        _append_locked(root, event_id, row[0], row[1], expected_generation=generation[0])
        removed = _reconcile_locked(connection, root=root, expected_generation=generation[0], owner_time=now)
        if removed < 1 or connection.execute("SELECT 1 FROM events WHERE event_id=?", (event_id,)).fetchone() is not None:
            raise RuntimeError("Deletion recovery unavailable")
    if not latch.recovery_completed(recovery):
        raise RuntimeError("Deletion recovery unavailable")
    return True
