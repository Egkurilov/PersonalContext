"""Append content-expiry markers under the same protected journal lock."""

import sqlite3
from collections.abc import Callable
from pathlib import Path

from personalcontext.ingest.deletion.binding import _BINDING
from personalcontext.ingest.deletion.content_marker import content_marker
from personalcontext.ingest.deletion.coverage import MarkerCoverage
from personalcontext.ingest.deletion.key_vault import _open_key
from personalcontext.ingest.deletion.marker import deletion_marker
from personalcontext.ingest.deletion.schema_guard import supported_tables
from personalcontext.ingest.deletion.store import _append_verified_marker, _load_locked


def append_expired_content_locked(connection: sqlite3.Connection, *, root: Path, now: int,
                                  limit: int, generation: str, clock_guard: Callable[[], int] | None = None) -> tuple[str, ...]:
    """Caller holds the journal lock; no content or identifier is logged."""
    if limit <= 0:
        return ()
    connection.execute("BEGIN IMMEDIATE")
    try:
        if (connection.execute("SELECT version_num FROM alembic_version").fetchall() != [("0021",)]
                or not supported_tables(connection)
                or connection.execute("SELECT value FROM app_metadata WHERE key=?", (_BINDING,)).fetchone() != (generation,)
                or connection.execute("SELECT 1 FROM jobs WHERE status='running' LIMIT 1").fetchone()
                or connection.execute("SELECT 1 FROM contents WHERE typeof(expires_at)!='integer' OR expires_at<0 LIMIT 1").fetchone()):
            raise RuntimeError("Content retention unavailable")
        protected, _, markers, checkpoint = _load_locked(root, expected_generation=generation)
        key = _open_key(protected)
        coverage = MarkerCoverage(markers)
        if clock_guard is not None:
            clock_guard()
        rows = connection.execute("SELECT c.event_id,e.source_id,e.source_event_key,e.job_key,j.kind,j.status "
            "FROM contents c LEFT JOIN events e ON e.event_id=c.event_id "
            "LEFT JOIN jobs j ON j.idempotency_key=e.job_key "
            "WHERE c.expires_at<=? AND e.expires_at>? ORDER BY c.expires_at,c.event_id LIMIT ?",
            (now, now, limit)).fetchall()
        if any(not isinstance(row[0], str) or row[3] != "event:" + row[0]
               or row[4] != "event.normalize.v1" or row[5] not in ("pending", "done", "failed") for row in rows):
            raise RuntimeError("Content retention unavailable")
        for event, source, source_key, *_ in rows:
            marker = content_marker(key, event, source, source_key)
            if not coverage.covers(marker, deletion_marker(key, event, source, source_key)):
                if clock_guard is not None:
                    clock_guard()
                checkpoint = _append_verified_marker(root, protected, checkpoint, marker)
                coverage.add(marker)
        return tuple(row[0] for row in rows)
    finally:
        connection.rollback()
