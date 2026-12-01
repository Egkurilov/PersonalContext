"""Scan a verified deletion journal and SQLite WAL snapshot off the writer."""

import sqlite3
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

from personalcontext.ingest.deletion.binding import _BINDING
from personalcontext.ingest.deletion.checkpoint import Checkpoint
from personalcontext.ingest.deletion.content_reconcile import content_removals
from personalcontext.ingest.deletion.key_vault import _open_key
from personalcontext.ingest.deletion.marker import _identity_macs
from personalcontext.ingest.deletion.schema_guard import supported_tables
from personalcontext.ingest.deletion.store import _load_locked
from personalcontext.ingest.deletion.store_guard import protected_store

_DEADLINE = 180


@dataclass(repr=False)
class ReconciliationSnapshot:
    connection: sqlite3.Connection = field(repr=False)
    version: int
    checkpoint: Checkpoint = field(repr=False)
    remove: list[tuple[str, str]] = field(repr=False)
    remove_content: list[str] = field(default_factory=list, repr=False)

    def close(self) -> None:
        self.connection.close()


def scan_snapshot(path: Path, root: Path, cancelled: threading.Event,
                  expected_generation: str | None = None) -> ReconciliationSnapshot:
    deadline = time.monotonic() + _DEADLINE
    db = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=5, check_same_thread=False)
    try:
        db.set_progress_handler(lambda: int(cancelled.is_set() or time.monotonic() >= deadline), 10000)
        with protected_store(root):
            protected, _, markers, checkpoint = _load_locked(root, expected_generation=expected_generation)
            key = _open_key(protected)
            version = db.execute("PRAGMA data_version").fetchone()[0]
            db.execute("BEGIN")
            binding = db.execute("SELECT value FROM app_metadata WHERE key=?", (_BINDING,)).fetchone()
            if binding != (checkpoint.generation.hex(),):
                raise ValueError("Deletion reconciliation unavailable")
            if db.execute("SELECT version_num FROM alembic_version").fetchall() != [("0021",)] or not supported_tables(db):
                raise ValueError("Deletion reconciliation unavailable")
        if db.execute("SELECT 1 FROM jobs j LEFT JOIN events e ON e.job_key=j.idempotency_key "
                      "WHERE j.kind!='event.normalize.v1' OR e.job_key IS NULL LIMIT 1").fetchone():
            raise ValueError("Deletion reconciliation unavailable")
        if db.execute("SELECT 1 FROM jobs WHERE status='running' LIMIT 1").fetchone():
            raise ValueError("Deletion reconciliation unavailable")
        event_macs = {marker.event_mac for marker in markers}
        source_macs = {marker.source_mac for marker in markers}
        rows = db.execute("SELECT e.event_id,e.source_id,e.source_event_key,e.job_key,j.kind,j.status "
                          "FROM events e LEFT JOIN jobs j ON j.idempotency_key=e.job_key")
        remove: list[tuple[str, str]] = []
        for event, source, source_key, job, kind, status in rows:
            if cancelled.is_set() or time.monotonic() >= deadline:
                raise RuntimeError("Deletion scan unavailable")
            if (not isinstance(event, str) or job != "event:" + event or kind != "event.normalize.v1"
                    or status not in ("pending", "running", "done", "failed")):
                raise ValueError("Deletion reconciliation unavailable")
            event_mac, source_mac = _identity_macs(key, event, source, source_key)
            if event_mac in event_macs or source_mac in source_macs:
                if status == "running":
                    raise ValueError("Deletion reconciliation unavailable")
                remove.append((event, job))
        if cancelled.is_set() or time.monotonic() >= deadline:
            raise RuntimeError("Deletion scan unavailable")
        content = content_removals(db, key, event_macs, source_macs)
        if cancelled.is_set() or time.monotonic() >= deadline:
            raise RuntimeError("Deletion scan unavailable")
        return ReconciliationSnapshot(db, version, checkpoint, remove, content)
    except BaseException:
        db.close()
        raise
