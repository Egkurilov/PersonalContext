"""Bounded internal expiry using the authenticated deletion journal."""

import sqlite3
from collections.abc import Callable
from pathlib import Path

from personalcontext.ingest.deletion.content_expire_markers import (
    append_expired_content_locked,
)
from personalcontext.ingest.deletion.expire_markers import append_expired_locked
from personalcontext.ingest.deletion.reconcile import _reconcile_locked
from personalcontext.ingest.deletion.retention_clock import observe_retention_time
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


def prepare_expiry(connection: sqlite3.Connection, *, latch: CaptureLatch, now: int,
                   clock_guard: Callable[[], int] | None = None) -> int | None:
    if (connection.in_transaction or connection.execute("PRAGMA foreign_keys").fetchone() != (1,)
            or type(now) is not int or not 0 <= now <= 2**53 - 1):
        raise ValueError("Retention unavailable")
    observe_retention_time(connection, now, clock_guard=clock_guard)
    if (connection.execute("SELECT 1 FROM events WHERE typeof(expires_at)!='integer' OR expires_at<0 OR expires_at<=? "
                           "LIMIT 1", (now,)).fetchone() is None
            and connection.execute("SELECT 1 FROM contents WHERE typeof(expires_at)!='integer' OR expires_at<0 OR expires_at<=? "
                                   "LIMIT 1", (now,)).fetchone() is None):
        return None
    recovery = latch.require_recovery()
    if not latch.drain(10):
        raise RuntimeError("Retention unavailable")
    return recovery


def _expire_batch(connection: sqlite3.Connection, *, root: Path, latch: CaptureLatch, now: int) -> int:
    recovery = prepare_expiry(connection, latch=latch, now=now)
    if recovery is None:
        return 0
    with protected_store(root):
        generation, identities = append_expired_locked(connection, root=root, now=now, limit=MAX_BATCH)
        contents = append_expired_content_locked(connection, root=root, now=now, limit=MAX_BATCH - len(identities),
                                                generation=generation)
        marked = len(identities) + len(contents)
        removed = _reconcile_locked(connection, root=root, expected_generation=generation)
        if removed < len(identities) or any(connection.execute("SELECT 1 FROM contents WHERE event_id=?", (event,)).fetchone()
                                            for event in contents):
            raise RuntimeError("Retention unavailable")
    if not latch.recovery_completed(recovery):
        raise RuntimeError("Retention unavailable")
    return marked
