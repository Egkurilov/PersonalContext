"""Commit a reconciliation only while its database and journal remain unchanged."""

import sqlite3
import time
from pathlib import Path

from personalcontext.audit.record import record_audit
from personalcontext.ingest.deletion.binding import _BINDING
from personalcontext.ingest.deletion.snapshot_scan import ReconciliationSnapshot
from personalcontext.ingest.deletion.store import _load_locked
from personalcontext.ingest.deletion.store_guard import protected_store


def commit_snapshot(connection: sqlite3.Connection, *, root: Path, snapshot: ReconciliationSnapshot) -> int | None:
    if connection.in_transaction or connection.execute("PRAGMA foreign_keys").fetchone() != (1,):
        raise ValueError("Deletion reconciliation unavailable")
    with protected_store(root):
        _, _, _, checkpoint = _load_locked(root)
        if checkpoint != snapshot.checkpoint:
            return None
        connection.execute("BEGIN IMMEDIATE")
        try:
            binding = connection.execute("SELECT value FROM app_metadata WHERE key=?", (_BINDING,)).fetchone()
            snapshot.connection.rollback()
            version = snapshot.connection.execute("PRAGMA data_version").fetchone()[0]
            if binding != (checkpoint.generation.hex(),) or version != snapshot.version:
                connection.rollback()
                return None
            for event, job in snapshot.remove:
                if connection.execute("DELETE FROM events WHERE event_id=? AND job_key=?", (event, job)).rowcount != 1:
                    raise ValueError("Deletion reconciliation unavailable")
                if connection.execute("DELETE FROM jobs WHERE idempotency_key=?", (job,)).rowcount != 1:
                    raise ValueError("Deletion reconciliation unavailable")
            if snapshot.remove:
                record_audit(connection, "deletion_recovery", "system", int(time.time()))
            connection.commit()
            return len(snapshot.remove)
        except BaseException:
            connection.rollback()
            raise
