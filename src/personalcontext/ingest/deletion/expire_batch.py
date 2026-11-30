"""Bounded internal expiry using the authenticated deletion journal."""

import sqlite3
from pathlib import Path

from personalcontext.ingest.deletion.binding import _BINDING, _GENERATION
from personalcontext.ingest.deletion.reconcile import _reconcile_locked
from personalcontext.ingest.deletion.retention_clock import observe_retention_time
from personalcontext.ingest.deletion.schema_guard import supported_tables
from personalcontext.ingest.deletion.store import _append_verified_locked, _load_locked
from personalcontext.ingest.deletion.store_guard import protected_store
from personalcontext.privacy.runtime.latch import CaptureLatch

MAX_BATCH = 400


def expire_batch(connection: sqlite3.Connection, *, root: Path, latch: CaptureLatch, now: int) -> int:
    """Run on the single writer; caller owns scheduling and trusted clock policy."""
    try:
        return _expire_batch(connection, root=root, latch=latch, now=now)
    except Exception:
        if not latch.is_paused():
            latch.pause()
        raise


def _expire_batch(connection: sqlite3.Connection, *, root: Path, latch: CaptureLatch, now: int) -> int:
    if (connection.in_transaction or connection.execute("PRAGMA foreign_keys").fetchone() != (1,)
            or type(now) is not int or not 0 <= now <= 2**53 - 1):
        raise ValueError("Retention unavailable")
    observe_retention_time(connection, now)
    if connection.execute("SELECT 1 FROM events WHERE typeof(expires_at)!='integer' OR expires_at<0 OR expires_at<=? "
                          "LIMIT 1", (now,)).fetchone() is None:
        return 0
    recovery = latch.require_recovery()
    if not latch.drain(10):
        raise RuntimeError("Retention unavailable")
    with protected_store(root):
        connection.execute("BEGIN IMMEDIATE")
        try:
            if (connection.execute("SELECT version_num FROM alembic_version").fetchall() != [("0019",)]
                    or not supported_tables(connection)):
                raise RuntimeError("Retention unavailable")
            binding = connection.execute("SELECT value FROM app_metadata WHERE key=?", (_BINDING,)).fetchone()
            if binding is None or not isinstance(binding[0], str) or _GENERATION.fullmatch(binding[0]) is None:
                raise RuntimeError("Retention unavailable")
            generation = binding[0]
            protected, _, _, checkpoint = _load_locked(root, expected_generation=generation)
            if connection.execute("SELECT 1 FROM jobs WHERE status='running' LIMIT 1").fetchone():
                raise RuntimeError("Retention unavailable")
            if connection.execute("SELECT 1 FROM events WHERE typeof(expires_at)!='integer' OR expires_at<0 LIMIT 1").fetchone():
                raise RuntimeError("Retention unavailable")
            rows = connection.execute("SELECT e.event_id,e.source_id,e.source_event_key,e.job_key,j.kind,j.status "
                                      "FROM events e LEFT JOIN jobs j ON j.idempotency_key=e.job_key "
                                      "WHERE e.expires_at<=? ORDER BY e.expires_at,e.event_id LIMIT ?", (now, MAX_BATCH)).fetchall()
            if any(not isinstance(row[0], str) or row[3] != "event:" + row[0]
                   or row[4] != "event.normalize.v1" or row[5] not in ("pending", "done", "failed") for row in rows):
                raise RuntimeError("Retention unavailable")
            for event_id, source_id, source_key, *_ in rows:
                checkpoint = _append_verified_locked(root, protected, checkpoint, event_id, source_id, source_key)
        finally:
            connection.rollback()
        removed = _reconcile_locked(connection, root=root, expected_generation=generation)
        if removed < len(rows):
            raise RuntimeError("Retention unavailable")
    if not latch.recovery_completed(recovery):
        raise RuntimeError("Retention unavailable")
    return len(rows)
