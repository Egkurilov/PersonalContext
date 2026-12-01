"""Reanchor a stopped retention clock after explicit owner confirmation."""

import hmac
import sqlite3
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Literal

from personalcontext.audit.record import record_audit
from personalcontext.auth.owner_sessions import authorize_mutation
from personalcontext.ingest.deletion.binding import _BINDING, _GENERATION
from personalcontext.ingest.deletion.clock_recovery.authorizer import authorize
from personalcontext.ingest.deletion.clock_recovery.latch import reserved
from personalcontext.ingest.deletion.retention_clock import (
    _KEY,
    _MAX,
    _MONO_ANCHOR,
    _MONO_LAST,
    _TOLERANCE,
    _WALL_ANCHOR,
    _read,
)
from personalcontext.ingest.deletion.schema_guard import supported_tables
from personalcontext.ingest.deletion.store import _load_locked
from personalcontext.ingest.deletion.store_guard import protected_store
from personalcontext.jobs.ledger_token import LedgerConnection
from personalcontext.privacy.runtime.latch import CaptureLatch


def recover_clock(connection: sqlite3.Connection, *, root: Path, latch: CaptureLatch, token: object, csrf: object,
                  reservation: int, clock: Callable[[], int], monotonic: Callable[[], int]) -> Literal["ok", "forbidden", "conflict"]:
    """Caller must establish a stopped clock-failed scheduler and explicit owner confirmation."""
    if (type(connection) is not LedgerConnection or connection.owner_thread != threading.get_ident()
            or connection.in_transaction or not reserved(latch, reservation)):
        return "conflict"
    wall0, mono0 = clock(), monotonic()
    if any(type(value) is not int or not 0 <= value <= _MAX for value in (wall0, mono0)):
        return "conflict"
    with protected_store(root):
        _, _, _, checkpoint = _load_locked(root, persist_recovery=False)
        sqlite3.Connection.set_authorizer(connection, authorize)
        try:
            connection.execute("BEGIN IMMEDIATE")
            if not authorize_mutation(connection, token, csrf, wall0):
                connection.rollback()
                return "forbidden"
            if (connection.execute("SELECT 1 FROM sqlite_temp_master LIMIT 1").fetchone() is not None
                    or connection.execute("SELECT version_num FROM alembic_version").fetchall() != [("0021",)]
                    or not supported_tables(connection)):
                connection.rollback()
                return "conflict"
            binding = connection.execute("SELECT value FROM app_metadata WHERE key=?", (_BINDING,)).fetchone()
            if (binding is None or not isinstance(binding[0], str) or _GENERATION.fullmatch(binding[0]) is None
                    or not hmac.compare_digest(binding[0], checkpoint.generation.hex())):
                connection.rollback()
                return "conflict"
            previous, anchor, old_mono, last_mono = (_read(connection, key) for key in
                                                       (_KEY, _WALL_ANCHOR, _MONO_ANCHOR, _MONO_LAST))
            wall1, mono1 = clock(), monotonic()
            if (any(value is None for value in (previous, anchor, old_mono, last_mono))
                    or any(type(value) is not int or not 0 <= value <= _MAX for value in (wall1, mono1))):
                connection.rollback()
                return "conflict"
            assert previous is not None and anchor is not None and old_mono is not None and last_mono is not None
            if (anchor > previous or old_mono > last_mono or wall0 < previous or wall1 < wall0 or mono1 < mono0
                    or wall1 - wall0 > mono1 - mono0 + _TOLERANCE or not reserved(latch, reservation)):
                connection.rollback()
                return "conflict"
            if not authorize_mutation(connection, token, csrf, wall1):
                connection.rollback()
                return "forbidden"
            if not reserved(latch, reservation):
                connection.rollback()
                return "conflict"
            values = ((_KEY, wall1), (_WALL_ANCHOR, wall1), (_MONO_ANCHOR, mono1), (_MONO_LAST, mono1))
            for key, value in values:
                if connection.execute("UPDATE app_metadata SET value=? WHERE key=?", (str(value), key)).rowcount != 1:
                    raise ValueError("Retention recovery unavailable")
            record_audit(connection, "deletion_recovery", "owner", wall1)
            wall2, mono2 = clock(), monotonic()
            if (any(type(value) is not int or not 0 <= value <= _MAX for value in (wall2, mono2))
                    or wall2 < wall1 or mono2 < mono1 or wall2 - wall1 > mono2 - mono1 + _TOLERANCE
                    or not reserved(latch, reservation)):
                connection.rollback()
                return "conflict"
            if not authorize_mutation(connection, token, csrf, wall2):
                connection.rollback()
                return "forbidden"
            connection.commit()
            return "ok"
        except BaseException:
            connection.rollback()
            raise
        finally:
            sqlite3.Connection.set_authorizer(connection, connection._allow)
