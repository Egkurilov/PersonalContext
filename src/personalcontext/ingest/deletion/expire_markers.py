"""Append a bounded expiry batch while holding the deletion-store lock."""

import sqlite3
from collections.abc import Callable
from pathlib import Path

from personalcontext.ingest.deletion.binding import _BINDING, _GENERATION
from personalcontext.ingest.deletion.coverage import MarkerCoverage
from personalcontext.ingest.deletion.key_vault import _open_key
from personalcontext.ingest.deletion.marker import deletion_marker
from personalcontext.ingest.deletion.schema_guard import supported_tables
from personalcontext.ingest.deletion.store import _append_verified_marker, _load_locked


def append_expired_locked(connection: sqlite3.Connection, *, root: Path, now: int, limit: int,
                          clock_guard: Callable[[], int] | None = None) -> tuple[str, tuple[str, ...]]:
    """The caller holds the store lock until journal-backed reconciliation completes."""
    connection.execute("BEGIN IMMEDIATE")
    try:
        if (connection.execute("SELECT version_num FROM alembic_version").fetchall() != [("0021",)]
                or not supported_tables(connection)):
            raise RuntimeError("Retention unavailable")
        binding = connection.execute("SELECT value FROM app_metadata WHERE key=?", (_BINDING,)).fetchone()
        if binding is None or not isinstance(binding[0], str) or _GENERATION.fullmatch(binding[0]) is None:
            raise RuntimeError("Retention unavailable")
        generation = binding[0]
        protected, _, markers, checkpoint = _load_locked(root, expected_generation=generation)
        coverage, key = MarkerCoverage(markers), _open_key(protected)
        if connection.execute("SELECT 1 FROM jobs WHERE status='running' LIMIT 1").fetchone():
            raise RuntimeError("Retention unavailable")
        if connection.execute("SELECT 1 FROM events WHERE typeof(expires_at)!='integer' OR expires_at<0 LIMIT 1").fetchone():
            raise RuntimeError("Retention unavailable")
        if clock_guard is not None:
            clock_guard()
        rows = connection.execute("SELECT e.event_id,e.source_id,e.source_event_key,e.job_key,j.kind,j.status "
                                  "FROM events e LEFT JOIN jobs j ON j.idempotency_key=e.job_key "
                                  "WHERE e.expires_at<=? ORDER BY e.expires_at,e.event_id LIMIT ?", (now, limit)).fetchall()
        if any(not isinstance(row[0], str) or row[3] != "event:" + row[0]
               or row[4] != "event.normalize.v1" or row[5] not in ("pending", "done", "failed") for row in rows):
            raise RuntimeError("Retention unavailable")
        for event_id, source_id, source_key, *_ in rows:
            marker = deletion_marker(key, event_id, source_id, source_key)
            if not coverage.covers(marker):
                if clock_guard is not None:
                    clock_guard()
                checkpoint = _append_verified_marker(root, protected, checkpoint, marker)
                coverage.add(marker)
        return generation, tuple(row[0] for row in rows)
    finally:
        connection.rollback()
