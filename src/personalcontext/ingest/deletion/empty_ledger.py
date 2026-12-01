"""Validate a plain SQLite ledger when the authenticated journal is empty."""

import sqlite3

from personalcontext.ingest.deletion.marker import _validate_identity


def validate_empty_ledger(connection: sqlite3.Connection, key: bytes) -> None:
    """Caller checks orphan jobs first, holds the journal lock and validates content separately."""
    invalid = connection.execute(
        "SELECT 1 FROM jobs WHERE kind IS NULL OR kind COLLATE BINARY!='event.normalize.v1' OR status IS NULL "
        "OR status COLLATE BINARY NOT IN ('pending','running','done','failed') LIMIT 1"
    ).fetchone()
    missing = connection.execute("SELECT job_key COLLATE BINARY FROM events EXCEPT "
                                 "SELECT idempotency_key COLLATE BINARY FROM jobs LIMIT 1").fetchone()
    if invalid is not None or missing is not None:
        raise ValueError("Deletion reconciliation unavailable")
    for event_id, source_id, source_key, job_key in connection.execute(
        "SELECT event_id,source_id,source_event_key,job_key FROM events"
    ):
        if type(event_id) is not str or job_key != "event:" + event_id:
            raise ValueError("Deletion reconciliation unavailable")
        _validate_identity(key, event_id, source_id, source_key)
