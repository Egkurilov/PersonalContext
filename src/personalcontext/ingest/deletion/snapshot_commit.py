"""Commit a reconciliation only while its database and journal remain unchanged."""

import sqlite3
import time
from collections.abc import Callable
from pathlib import Path

from personalcontext.audit.record import record_audit
from personalcontext.ingest.deletion.binding import _BINDING
from personalcontext.ingest.deletion.snapshot_scan import ReconciliationSnapshot
from personalcontext.ingest.deletion.store import _load_locked
from personalcontext.ingest.deletion.store_guard import protected_store
from personalcontext.jobs.ledger_token import LedgerToken, token_unchanged


def commit_snapshot(connection: sqlite3.Connection, *, root: Path, snapshot: ReconciliationSnapshot,
                    token: LedgerToken | None = None, clock_guard: Callable[[], int] | None = None) -> int | None:
    if connection.in_transaction or connection.execute("PRAGMA foreign_keys").fetchone() != (1,):
        raise ValueError("Deletion reconciliation unavailable")
    with protected_store(root):
        _, _, _, checkpoint = _load_locked(root)
        if checkpoint != snapshot.checkpoint:
            return None
        connection.execute("BEGIN IMMEDIATE")
        try:
            if clock_guard is not None:
                clock_guard()
            binding = connection.execute("SELECT value FROM app_metadata WHERE key=?", (_BINDING,)).fetchone()
            snapshot.connection.rollback()
            if token is None:
                unchanged = snapshot.connection.execute("PRAGMA data_version").fetchone()[0] == snapshot.version
            else:
                unchanged = token_unchanged(connection, token)
            if binding != (checkpoint.generation.hex(),) or not unchanged:
                connection.rollback()
                return None
            for event in snapshot.remove_content:
                if clock_guard is not None:
                    clock_guard()
                if connection.execute("DELETE FROM contents WHERE event_id=?", (event,)).rowcount != 1:
                    raise ValueError("Deletion reconciliation unavailable")
            for event, job in snapshot.remove:
                if clock_guard is not None:
                    clock_guard()
                if connection.execute("DELETE FROM events WHERE event_id=? AND job_key=?", (event, job)).rowcount != 1:
                    raise ValueError("Deletion reconciliation unavailable")
                if connection.execute("DELETE FROM jobs WHERE idempotency_key=?", (job,)).rowcount != 1:
                    raise ValueError("Deletion reconciliation unavailable")
            if snapshot.remove or snapshot.remove_content:
                record_audit(connection, "deletion_recovery", "system", int(time.time()))
            if clock_guard is not None:
                clock_guard()
            connection.commit()
            return len(snapshot.remove)
        except BaseException:
            connection.rollback()
            raise
