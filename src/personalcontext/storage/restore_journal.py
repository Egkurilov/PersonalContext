"""Verify revision 0018's journal before publishing a restored ledger."""

import os
import sqlite3
import time
from pathlib import Path

from personalcontext.ingest.deletion.binding import _BINDING, _GENERATION
from personalcontext.ingest.deletion.reconcile import reconcile_ledger

_TABLES = {
    "alembic_version", "app_metadata", "auth_attempts", "auth_rate_clocks", "bootstrap_codes",
    "capture_policy", "capture_policy_grants", "capture_policy_sources", "devices", "events",
    "extension_devices", "extension_pairings", "jobs", "mcp_credentials", "owner_credentials",
    "owner_sessions", "pairing_codes", "privacy_filter_rules", "private_network_candidate",
    "security_audit", "sources",
}


def reconcile_snapshot(snapshot: sqlite3.Connection) -> None:
    """Reject unsupported data and bind restore to the current protected journal."""
    try:
        tables = {row[0] for row in snapshot.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if "events" not in tables:
            return  # Legacy schemas cannot contain ledger events; remain unbound after migration.
        if (tables != _TABLES or snapshot.execute("SELECT version_num FROM alembic_version").fetchall() != [("0018",)]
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
        root = Path(os.environ["LOCALAPPDATA"]) / "PersonalContext" / "data" / "deletion"
        reconcile_ledger(snapshot, root=root, expected_generation=row[0])
        now = int(time.time())
        if now < 0 or snapshot.execute("SELECT 1 FROM events WHERE typeof(expires_at)!='integer' OR expires_at<=? LIMIT 1",
                                       (now,)).fetchone():
            raise ValueError("Expired events need retention reconciliation")
    except (KeyError, ValueError, OSError, sqlite3.Error):
        raise sqlite3.DatabaseError("Event restore requires deletion reconciliation") from None
