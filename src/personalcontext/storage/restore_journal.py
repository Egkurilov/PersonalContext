"""Verify a revision 0018 through 0021 journal before publishing a restored ledger."""

import os
import sqlite3
import time
from pathlib import Path

from personalcontext.ingest.deletion.binding import _BINDING, _GENERATION
from personalcontext.ingest.deletion.reconcile import reconcile_ledger
from personalcontext.ingest.deletion.schema_guard import supported_tables
from personalcontext.storage.snapshot_leases.retire import retire_snapshot_leases


def reconcile_snapshot(snapshot: sqlite3.Connection) -> None:
    """Reject unsupported data and bind restore to the current protected journal."""
    try:
        tables = {row[0] for row in snapshot.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if "events" not in tables:
            return  # Legacy schemas cannot contain ledger events; remain unbound after migration.
        if (not supported_tables(snapshot) or snapshot.execute("SELECT version_num FROM alembic_version").fetchall()
                not in ([("0018",)], [("0019",)], [("0020",)], [("0021",)])
                or snapshot.execute("SELECT 1 FROM sqlite_master WHERE type IN ('trigger','view') LIMIT 1").fetchone()):
            raise ValueError("Unsupported snapshot")
        row = snapshot.execute("SELECT value FROM app_metadata WHERE key=?", (_BINDING,)).fetchone()
        if row is None or not isinstance(row[0], str) or _GENERATION.fullmatch(row[0]) is None:
            raise ValueError("Missing journal binding")
        if snapshot.execute("SELECT 1 FROM jobs j LEFT JOIN events e ON e.job_key=j.idempotency_key "
                            "WHERE j.kind!='event.normalize.v1' OR e.job_key IS NULL LIMIT 1").fetchone():
            raise ValueError("Unsupported job")
        snapshot.commit()
        snapshot.execute("PRAGMA foreign_keys=ON")
        if snapshot.execute("PRAGMA foreign_key_check").fetchone() is not None:
            raise ValueError("Invalid references")
        retire_snapshot_leases(snapshot)
        root = Path(os.environ["LOCALAPPDATA"]) / "PersonalContext" / "data" / "deletion"
        reconcile_ledger(snapshot, root=root, expected_generation=row[0])
        now = int(time.time())
        if now < 0 or snapshot.execute("SELECT 1 FROM events WHERE typeof(expires_at)!='integer' OR expires_at<=? LIMIT 1",
                                       (now,)).fetchone():
            raise ValueError("Expired events need retention reconciliation")
        if "contents" in tables and snapshot.execute("SELECT 1 FROM contents WHERE expires_at<=? LIMIT 1", (now,)).fetchone():
            raise ValueError("Expired content needs retention reconciliation")
    except (KeyError, ValueError, OSError, sqlite3.Error):
        raise sqlite3.DatabaseError("Event restore requires deletion reconciliation") from None
