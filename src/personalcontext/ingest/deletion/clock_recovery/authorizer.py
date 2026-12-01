"""Confine recovery writes to its direct metadata, session and audit changes."""

import sqlite3


def authorize(action: int, first: str | None, second: str | None,
              database: str | None, source: str | None) -> int:
    dml = (sqlite3.SQLITE_INSERT, sqlite3.SQLITE_UPDATE, sqlite3.SQLITE_DELETE)
    if action in dml:
        allowed = {"app_metadata": {sqlite3.SQLITE_UPDATE},
                   "owner_sessions": {sqlite3.SQLITE_UPDATE, sqlite3.SQLITE_DELETE},
                   "security_audit": {sqlite3.SQLITE_INSERT}}
        if source is not None or database != "main" or action not in allowed.get((first or "").lower(), set()):
            return sqlite3.SQLITE_DENY
    ddl = (sqlite3.SQLITE_ATTACH, sqlite3.SQLITE_DETACH, sqlite3.SQLITE_ALTER_TABLE,
           sqlite3.SQLITE_CREATE_TABLE, sqlite3.SQLITE_DROP_TABLE, sqlite3.SQLITE_CREATE_TRIGGER,
           sqlite3.SQLITE_DROP_TRIGGER, sqlite3.SQLITE_CREATE_INDEX, sqlite3.SQLITE_DROP_INDEX,
           sqlite3.SQLITE_CREATE_VIEW, sqlite3.SQLITE_DROP_VIEW, sqlite3.SQLITE_CREATE_VTABLE,
           sqlite3.SQLITE_DROP_VTABLE, sqlite3.SQLITE_CREATE_TEMP_TABLE, sqlite3.SQLITE_DROP_TEMP_TABLE,
           sqlite3.SQLITE_CREATE_TEMP_TRIGGER, sqlite3.SQLITE_DROP_TEMP_TRIGGER,
           sqlite3.SQLITE_CREATE_TEMP_INDEX, sqlite3.SQLITE_DROP_TEMP_INDEX,
           sqlite3.SQLITE_CREATE_TEMP_VIEW, sqlite3.SQLITE_DROP_TEMP_VIEW,
           sqlite3.SQLITE_REINDEX, sqlite3.SQLITE_ANALYZE)
    if action in ddl or (action == sqlite3.SQLITE_PRAGMA and second is not None):
        return sqlite3.SQLITE_DENY
    return sqlite3.SQLITE_OK
