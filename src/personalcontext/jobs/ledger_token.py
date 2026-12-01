"""Conservative writer-operation token with an explicit status-read allowlist."""

import sqlite3
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from functools import partial
from typing import Any


class LedgerConnection(sqlite3.Connection):
    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.ledger_epoch = 0
        self.owner_thread = threading.get_ident()
        self.token_allowed = False
        sqlite3.Connection.set_authorizer(self, self._allow)

    def set_authorizer(self, _callback: Any, /) -> None:
        raise RuntimeError("Writer authorizer is managed internally")

    @staticmethod
    def _allow(_action: int, _first: str | None, _second: str | None,
               _database: str | None, _source: str | None) -> int:
        return sqlite3.SQLITE_OK

    @staticmethod
    def _status_only(action: int, first: str | None, second: str | None,
                     _database: str | None, _source: str | None) -> int:
        dml = (sqlite3.SQLITE_INSERT, sqlite3.SQLITE_UPDATE, sqlite3.SQLITE_DELETE)
        allowed = {"owner_sessions", "app_metadata"}
        if action in dml and (first is None or first.lower() not in allowed):
            return sqlite3.SQLITE_DENY
        if action in (sqlite3.SQLITE_ATTACH, sqlite3.SQLITE_DETACH, sqlite3.SQLITE_ALTER_TABLE,
                      sqlite3.SQLITE_CREATE_TABLE, sqlite3.SQLITE_DROP_TABLE, sqlite3.SQLITE_CREATE_TRIGGER,
                      sqlite3.SQLITE_DROP_TRIGGER, sqlite3.SQLITE_CREATE_INDEX, sqlite3.SQLITE_DROP_INDEX,
                      sqlite3.SQLITE_CREATE_VIEW, sqlite3.SQLITE_DROP_VIEW, sqlite3.SQLITE_CREATE_VTABLE,
                      sqlite3.SQLITE_DROP_VTABLE, sqlite3.SQLITE_CREATE_TEMP_TABLE, sqlite3.SQLITE_DROP_TEMP_TABLE,
                      sqlite3.SQLITE_CREATE_TEMP_TRIGGER, sqlite3.SQLITE_DROP_TEMP_TRIGGER,
                      sqlite3.SQLITE_CREATE_TEMP_INDEX, sqlite3.SQLITE_DROP_TEMP_INDEX,
                      sqlite3.SQLITE_CREATE_TEMP_VIEW, sqlite3.SQLITE_DROP_TEMP_VIEW,
                      sqlite3.SQLITE_REINDEX, sqlite3.SQLITE_ANALYZE):
            return sqlite3.SQLITE_DENY
        if action == sqlite3.SQLITE_PRAGMA and second is not None:
            return sqlite3.SQLITE_DENY
        return sqlite3.SQLITE_OK

    @staticmethod
    def _retention_status_only(action: int, first: str | None, second: str | None,
                               database: str | None, source: str | None) -> int:
        if action in (sqlite3.SQLITE_INSERT, sqlite3.SQLITE_UPDATE, sqlite3.SQLITE_DELETE) and (first or "").lower() == "app_metadata":
            return sqlite3.SQLITE_DENY
        return LedgerConnection._status_only(action, first, second, database, source)


@dataclass(frozen=True, repr=False)
class LedgerToken:
    connection: LedgerConnection = field(repr=False)
    epoch: int
    external: int


def _connection(connection: sqlite3.Connection) -> LedgerConnection:
    if not isinstance(connection, LedgerConnection) or connection.owner_thread != threading.get_ident():
        raise RuntimeError("Ledger token unavailable")
    return connection


def capture_token(connection: sqlite3.Connection) -> LedgerToken:
    tracked = _connection(connection)
    if connection.in_transaction or not tracked.token_allowed:
        raise RuntimeError("Ledger token unavailable")
    return LedgerToken(tracked, tracked.ledger_epoch, connection.execute("PRAGMA data_version").fetchone()[0])


def token_unchanged(connection: sqlite3.Connection, token: LedgerToken) -> bool:
    tracked = _connection(connection)
    if token.connection is not tracked:
        raise RuntimeError("Ledger token unavailable")
    if not connection.in_transaction:
        connection.execute("BEGIN IMMEDIATE")
    return (tracked.ledger_epoch == token.epoch
            and connection.execute("PRAGMA data_version").fetchone()[0] == token.external)


def run_tracked[T](connection: sqlite3.Connection, operation: Callable[[sqlite3.Connection], T]) -> T:
    from personalcontext.ingest.deletion.capacity_status.authorize import (
        authorize_capacity,
    )
    from personalcontext.ingest.deletion.preview.snapshot import (
        snapshot as deletion_preview,
    )
    from personalcontext.ingest.deletion.provision import eligibility
    from personalcontext.ingest.deletion.retention_status import retention_snapshot
    from personalcontext.ingest.deletion.snapshot_commit import commit_snapshot
    from personalcontext.jobs.status_writer import (
        status_authorization,
        status_completion,
    )
    from personalcontext.privacy.policy_status import policy_snapshot

    tracked = _connection(connection)
    tracked.token_allowed = operation is capture_token
    function = operation.func if type(operation) is partial else None
    is_commit = function is commit_snapshot
    is_status = (function is status_authorization or function is status_completion
                 or function is authorize_capacity or function is retention_snapshot or function is policy_snapshot
                 or function is eligibility.eligibility_snapshot or function is deletion_preview)
    if not tracked.token_allowed and not is_commit and not is_status and function is not token_unchanged:
        tracked.ledger_epoch += 1
    if is_status:
        authorizer = (tracked._retention_status_only if function in (retention_snapshot, policy_snapshot, eligibility.eligibility_snapshot, deletion_preview)
                      else tracked._status_only)
        sqlite3.Connection.set_authorizer(tracked, authorizer)
    try:
        return operation(connection)
    finally:
        if is_status:
            sqlite3.Connection.set_authorizer(tracked, tracked._allow)
        if is_commit:
            tracked.ledger_epoch += 1
        tracked.token_allowed = False
