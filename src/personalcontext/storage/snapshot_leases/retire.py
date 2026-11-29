"""Retire job leases in an isolated, unpublished SQLite backup snapshot."""

import math
import re
import sqlite3

_TOKEN = re.compile(r"[0-9a-f]{32}\Z")


def retire_snapshot_leases(snapshot: sqlite3.Connection) -> None:
    """Caller owns private memory; reject named disk and attached databases."""
    databases = snapshot.execute("PRAGMA database_list").fetchall()
    if (snapshot.in_transaction or not databases or databases[0] != (0, "main", "")
            or any(name not in ("main", "temp") or path != "" for _, name, path in databases)):
        raise ValueError("Isolated snapshot required")
    snapshot.execute("BEGIN IMMEDIATE")
    try:
        rows = snapshot.execute("SELECT attempts,lease_token,lease_until FROM jobs WHERE status='running'")
        for attempts, token, expiry in rows:
            if (type(attempts) is not int or not 1 <= attempts <= 5 or not isinstance(token, str)
                    or _TOKEN.fullmatch(token) is None or type(expiry) not in (int, float)
                    or not math.isfinite(expiry) or not 0 <= expiry <= 2**53 - 1):
                raise ValueError("Invalid snapshot lease")
        snapshot.execute("UPDATE jobs SET status='pending',retry_at=0,lease_token=NULL,lease_until=NULL "
                         "WHERE status='running'")
        snapshot.commit()
    except BaseException:
        snapshot.rollback()
        raise
