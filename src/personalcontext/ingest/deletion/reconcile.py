"""Apply verified deletion markers to the current event ledger and its outbox."""

import sqlite3
import time
from pathlib import Path

from personalcontext.audit.record import record_audit
from personalcontext.ingest.deletion.content_reconcile import content_removals
from personalcontext.ingest.deletion.empty_ledger import validate_empty_ledger
from personalcontext.ingest.deletion.key_vault import _open_key
from personalcontext.ingest.deletion.marker import _identity_macs, _validate_identity
from personalcontext.ingest.deletion.schema_guard import supported_tables
from personalcontext.ingest.deletion.store import _load_locked
from personalcontext.ingest.deletion.store_guard import protected_store
from personalcontext.jobs.ledger_token import LedgerConnection


def _unsupported_work(connection: sqlite3.Connection) -> bool:
    """Find unsupported jobs and unmatched keys without per-row index probes."""
    if connection.execute("SELECT 1 FROM jobs WHERE idempotency_key IS NULL "
                          "OR kind!='event.normalize.v1' LIMIT 1").fetchone():
        return True
    return connection.execute("SELECT idempotency_key COLLATE BINARY FROM jobs EXCEPT "
                              "SELECT job_key COLLATE BINARY FROM events LIMIT 1").fetchone() is not None


def reconcile_ledger(connection: sqlite3.Connection, *, root: Path, expected_generation: str | None = None) -> int:
    """Run on the single writer before capture or event-processing handlers start."""
    if connection.in_transaction or connection.execute("PRAGMA foreign_keys").fetchone() != (1,):
        raise ValueError("Deletion reconciliation unavailable")
    with protected_store(root):
        return _reconcile_locked(connection, root=root, expected_generation=expected_generation)


def _reconcile_locked(connection: sqlite3.Connection, *, root: Path, expected_generation: str | None = None,
                      owner_time: int | None = None) -> int:
    """Caller holds protected_store throughout journal validation and SQLite commit."""
    if connection.in_transaction or connection.execute("PRAGMA foreign_keys").fetchone() != (1,):
        raise ValueError("Deletion reconciliation unavailable")
    try:
        protected, _, markers, checkpoint = _load_locked(root, expected_generation=expected_generation)
    except OSError:
        raise ValueError("Deletion reconciliation unavailable") from None
    if expected_generation is not None and checkpoint.generation.hex() != expected_generation:
        raise ValueError("Deletion reconciliation unavailable")
    key = _open_key(protected)
    event_macs = {marker.event_mac for marker in markers}
    source_macs = {marker.source_mac for marker in markers}
    connection.execute("BEGIN IMMEDIATE")
    try:
        revision = connection.execute("SELECT version_num FROM alembic_version").fetchall()
        if revision not in ([("0018",)], [("0019",)], [("0020",)], [("0021",)]) or not supported_tables(connection):
            raise ValueError("Deletion reconciliation unavailable")
        if _unsupported_work(connection):
            raise ValueError("Deletion reconciliation unavailable")
        remove: list[tuple[str, str]] = []
        if not markers and type(connection) is LedgerConnection and connection.text_factory is str and connection.row_factory is None:
            validate_empty_ledger(connection, key)
        else:
            rows = connection.execute(
                "SELECT e.event_id,e.source_id,e.source_event_key,e.job_key,j.kind,j.status "
                "FROM events e LEFT JOIN jobs j ON j.idempotency_key=e.job_key"
            )
            for event_id, source_id, source_key, job_key, kind, status in rows:
                if (not isinstance(event_id, str) or job_key != "event:" + event_id
                        or kind != "event.normalize.v1" or status not in ("pending", "running", "done", "failed")):
                    raise ValueError("Deletion reconciliation unavailable")
                if not markers and all(type(value) is str for value in (event_id, source_id, source_key)):
                    _validate_identity(key, event_id, source_id, source_key)
                    continue
                event_mac, source_mac = _identity_macs(key, event_id, source_id, source_key)
                if event_mac in event_macs or source_mac in source_macs:
                    if status == "running":
                        raise ValueError("Deletion reconciliation unavailable")
                    remove.append((event_id, job_key))
        content = content_removals(connection, key, event_macs, source_macs) if revision == [("0021",)] else []
        if (remove or content) and connection.execute("SELECT 1 FROM jobs WHERE status='running' LIMIT 1").fetchone():
            raise ValueError("Deletion reconciliation unavailable")
        for event_id in content:
            if connection.execute("DELETE FROM contents WHERE event_id=?", (event_id,)).rowcount != 1:
                raise ValueError("Deletion reconciliation unavailable")
        for event_id, job_key in remove:
            if connection.execute("DELETE FROM events WHERE event_id=? AND job_key=?", (event_id, job_key)).rowcount != 1:
                raise ValueError("Deletion reconciliation unavailable")
            if connection.execute("DELETE FROM jobs WHERE idempotency_key=?", (job_key,)).rowcount != 1:
                raise ValueError("Deletion reconciliation unavailable")
        if (remove or content) and revision in ([("0019",)], [("0020",)], [("0021",)]):
            record_audit(connection, "event_delete" if owner_time is not None else "deletion_recovery",
                         "owner" if owner_time is not None else "system", int(time.time()) if owner_time is None else owner_time)
        connection.commit()
        return len(remove)
    except BaseException:
        connection.rollback()
        raise
