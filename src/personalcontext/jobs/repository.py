import math
import sqlite3
import time
import uuid


def has_running(connection: sqlite3.Connection) -> bool:
    return connection.execute("SELECT 1 FROM jobs WHERE status='running' LIMIT 1").fetchone() is not None


def enqueue(connection: sqlite3.Connection, kind: str, key: str) -> bool:
    connection.execute("BEGIN IMMEDIATE")
    previous = connection.execute("SELECT kind FROM jobs WHERE idempotency_key=?", (key,)).fetchone()
    if previous:
        if previous[0] != kind:
            raise ValueError("Idempotency key is already in use")
        return False
    connection.execute("INSERT INTO jobs(idempotency_key,kind,status) VALUES (?,?,'pending')", (key, kind))
    return True


def claim(connection: sqlite3.Connection, kinds: tuple[str, ...], lease_seconds: float) -> tuple[str, str, int, str] | None:
    if not kinds:
        return None
    now = time.time()
    connection.execute("BEGIN IMMEDIATE")
    placeholders = ",".join("?" for _ in kinds)
    rows = connection.execute(
        f"SELECT idempotency_key,kind,attempts,status,retry_at,lease_until,lease_token FROM jobs WHERE kind IN ({placeholders}) "
        "AND ((status='pending' AND retry_at<=?) OR (status='running' AND lease_until<=?)) "
        "ORDER BY retry_at,idempotency_key LIMIT 32", (*kinds, now, now),
    ).fetchall()
    for key, kind, attempts, status, retry_at, lease_until, lease_token in rows:
        previous = (key, kind, attempts, status, retry_at, lease_until, lease_token)
        guard = (" WHERE idempotency_key=? AND kind=? AND attempts=? AND status=? "
                 "AND retry_at=? AND lease_until IS ? AND lease_token IS ?")
        if attempts >= 5:
            changed = connection.execute("UPDATE jobs SET status='failed',lease_until=NULL,lease_token=NULL" + guard,
                                         previous).rowcount
            if changed != 1:
                raise RuntimeError("Job claim changed during transaction")
            continue
        claimed_at = time.time()
        if not math.isfinite(now) or not math.isfinite(claimed_at) or claimed_at < now:
            raise RuntimeError("Job claim clock unavailable")
        token = uuid.uuid4().hex
        changed = connection.execute("UPDATE jobs SET status='running',attempts=?,lease_until=?,lease_token=?" + guard,
                                     (attempts + 1, claimed_at + lease_seconds, token, *previous)).rowcount
        if changed != 1:
            raise RuntimeError("Job claim changed during transaction")
        return key, kind, attempts + 1, token
    return None


def finish(connection: sqlite3.Connection, key: str, token: str, attempts: int, succeeded: bool) -> None:
    connection.execute("BEGIN IMMEDIATE")
    now = time.time()
    status = "done" if succeeded else "failed" if attempts >= 5 else "pending"
    retry_at = 0 if succeeded else now + min(1800, 2 ** attempts)
    connection.execute(
        "UPDATE jobs SET status=?,retry_at=?,lease_until=NULL,lease_token=NULL "
        "WHERE idempotency_key=? AND status='running' AND lease_token=? AND attempts=? AND lease_until>?",
        (status, retry_at, key, token, attempts, now),
    )


def release(connection: sqlite3.Connection, key: str, token: str, attempts: int) -> None:
    """Return only the cancelled lease without consuming a retry."""
    connection.execute("BEGIN IMMEDIATE")
    connection.execute(
        "UPDATE jobs SET status='pending',attempts=attempts-1,retry_at=0,lease_until=NULL,lease_token=NULL "
        "WHERE idempotency_key=? AND status='running' AND lease_token=? AND attempts=? AND attempts>0",
        (key, token, attempts),
    )
