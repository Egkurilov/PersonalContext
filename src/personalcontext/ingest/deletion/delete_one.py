"""Internal single-event deletion; not exposed to HTTP or real collectors."""

import sqlite3
from collections.abc import Callable
from pathlib import Path

from personalcontext.auth.owner_sessions import authorize_mutation
from personalcontext.ingest.deletion.binding import _BINDING, _GENERATION
from personalcontext.ingest.deletion.coverage import MarkerCoverage
from personalcontext.ingest.deletion.key_vault import _open_key
from personalcontext.ingest.deletion.marker import deletion_marker
from personalcontext.ingest.deletion.preview.fingerprint import fingerprint
from personalcontext.ingest.deletion.reconcile import _reconcile_locked
from personalcontext.ingest.deletion.schema_guard import supported_tables
from personalcontext.ingest.deletion.store import _append_verified_marker, _load_locked
from personalcontext.ingest.deletion.store_guard import protected_store
from personalcontext.privacy.runtime.latch import CaptureLatch


def delete_one(connection: sqlite3.Connection, *, root: Path, latch: CaptureLatch, token: object,
               csrf: object, event_id: object, now: int, clock: Callable[[], int],
               expected_content: int | None = None, expected_fingerprint: bytes | None = None) -> bool:
    """On the single writer: authenticate, pause, mark durably, then reconcile."""
    if (connection.in_transaction or connection.execute("PRAGMA foreign_keys").fetchone() != (1,)
            or not isinstance(event_id, str) or len(event_id) != 36
            or (expected_content is not None and (type(expected_content) is not int or expected_content not in (0, 1)))
            or (expected_fingerprint is not None and (type(expected_fingerprint) is not bytes or len(expected_fingerprint) != 32))):
        return False
    connection.execute("BEGIN IMMEDIATE")
    try:
        if (not authorize_mutation(connection, token, csrf, now)
                or connection.execute("SELECT version_num FROM alembic_version").fetchall() != [("0021",)]
                or not supported_tables(connection)
                or (expected_fingerprint is not None and fingerprint(connection, event_id) != expected_fingerprint)
                or (expected_content is not None and connection.execute(
                    "SELECT EXISTS(SELECT 1 FROM contents WHERE event_id=?)", (event_id,)).fetchone()[0] != expected_content)
                or connection.execute("SELECT 1 FROM jobs WHERE status='running' LIMIT 1").fetchone()):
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
        connection.execute("BEGIN IMMEDIATE")
        try:
            current = connection.execute("SELECT e.source_id,e.source_event_key,e.job_key,j.kind,j.status "
                "FROM events e LEFT JOIN jobs j ON j.idempotency_key=e.job_key WHERE e.event_id=?", (event_id,)).fetchone()
            if (not authorize_mutation(connection, token, csrf, now)
                    or connection.execute("SELECT version_num FROM alembic_version").fetchall() != [("0021",)]
                    or not supported_tables(connection)
                    or (expected_fingerprint is not None and fingerprint(connection, event_id) != expected_fingerprint)
                    or (expected_content is not None and connection.execute(
                        "SELECT EXISTS(SELECT 1 FROM contents WHERE event_id=?)", (event_id,)).fetchone()[0] != expected_content)
                    or connection.execute("SELECT value FROM app_metadata WHERE key=?", (_BINDING,)).fetchone() != generation
                    or current != row or connection.execute("SELECT 1 FROM jobs WHERE status='running' LIMIT 1").fetchone()):
                return False
            protected, _, markers, checkpoint = _load_locked(root, expected_generation=generation[0])
            marker = deletion_marker(_open_key(protected), event_id, row[0], row[1])
            covered = MarkerCoverage(markers).covers(marker)
            checked_at = clock()
            if (type(checked_at) is not int or checked_at < now
                    or not authorize_mutation(connection, token, csrf, checked_at)):
                return False
            if not covered:
                _append_verified_marker(root, protected, checkpoint, marker)
        finally:
            connection.rollback()
        removed = _reconcile_locked(connection, root=root, expected_generation=generation[0], owner_time=checked_at)
        if removed < 1 or connection.execute("SELECT 1 FROM events WHERE event_id=?", (event_id,)).fetchone() is not None:
            raise RuntimeError("Deletion recovery unavailable")
    if not latch.recovery_completed(recovery):
        raise RuntimeError("Deletion recovery unavailable")
    return True
