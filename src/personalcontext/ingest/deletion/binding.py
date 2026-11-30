"""Explicit owner binding of a new empty ledger to a deletion journal."""

import re
import sqlite3
from pathlib import Path

from personalcontext.audit.record import record_audit
from personalcontext.auth.owner_sessions import authorize_mutation
from personalcontext.ingest.deletion.reconcile import reconcile_ledger
from personalcontext.ingest.deletion.schema_guard import supported_tables
from personalcontext.ingest.deletion.store import _load_locked
from personalcontext.ingest.deletion.store_guard import protected_store

_BINDING = "deletion:journal_generation"
_GENERATION = re.compile(r"[0-9a-f]{32}\Z")


def empty_profile(connection: sqlite3.Connection) -> bool:
    """Check provisioning and binding conditions within a writer transaction."""
    return (connection.in_transaction
            and connection.execute("SELECT version_num FROM alembic_version").fetchall() == [("0021",)]
            and supported_tables(connection)
            and connection.execute("SELECT 1 FROM events LIMIT 1").fetchone() is None
            and connection.execute("SELECT 1 FROM contents LIMIT 1").fetchone() is None
            and connection.execute("SELECT 1 FROM jobs LIMIT 1").fetchone() is None
            and connection.execute("SELECT 1 FROM app_metadata WHERE key=?", (_BINDING,)).fetchone() is None)


def bind_journal(connection: sqlite3.Connection, *, root: Path, token: object, csrf: object, now: int) -> bool:
    """Bind only an empty current ledger and an empty newly provisioned journal."""
    if connection.in_transaction or connection.execute("PRAGMA foreign_keys").fetchone() != (1,):
        return False
    with protected_store(root):
        _, _, markers, checkpoint = _load_locked(root, persist_recovery=False)
        if markers or checkpoint.count != 0:
            return False
        connection.execute("BEGIN IMMEDIATE")
        try:
            if not authorize_mutation(connection, token, csrf, now) or not empty_profile(connection):
                connection.rollback()
                return False
            connection.execute("INSERT INTO app_metadata(key,value) VALUES (?,?)", (_BINDING, checkpoint.generation.hex()))
            record_audit(connection, "policy_update", "owner", now)
            connection.commit()
            return True
        except BaseException:
            connection.rollback()
            raise


def reconcile_bound(connection: sqlite3.Connection, *, root: Path) -> int | None:
    """Reconcile an explicitly bound profile; unbound legacy profiles are unchanged."""
    row = connection.execute("SELECT value FROM app_metadata WHERE key=?", (_BINDING,)).fetchone()
    if row is None:
        return None
    if not isinstance(row[0], str) or _GENERATION.fullmatch(row[0]) is None:
        raise ValueError("Deletion reconciliation unavailable")
    return reconcile_ledger(connection, root=root, expected_generation=row[0])
