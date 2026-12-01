"""Bounded owner-authorized count snapshot; never deletes ledger records."""

import sqlite3
import time
from typing import Literal, TypedDict

from personalcontext.auth.owner_sessions import authorize_mutation
from personalcontext.ingest.deletion.schema_guard import supported_tables

Scope = Literal["event", "content"]


class Preview(TypedDict):
    scope: Scope
    events: int
    contents: int
    jobs: int


def _now() -> int:
    return int(time.time())


def snapshot(connection: sqlite3.Connection, *, token: object, csrf: object, event_id: str,
             scope: Scope) -> Preview | None:
    connection.execute("BEGIN IMMEDIATE")
    now = _now()
    if not authorize_mutation(connection, token, csrf, now):
        return None
    if connection.execute("SELECT version_num FROM alembic_version").fetchall() != [("0021",)] or not supported_tables(connection):
        raise ValueError("Preview unavailable")
    row = connection.execute(
        "SELECT EXISTS(SELECT 1 FROM events WHERE event_id=?), "
        "EXISTS(SELECT 1 FROM contents WHERE event_id=?), "
        "EXISTS(SELECT 1 FROM events e JOIN jobs j ON j.idempotency_key=e.job_key WHERE e.event_id=?)",
        (event_id, event_id, event_id),
    ).fetchone()
    later = _now()
    if later < now or not authorize_mutation(connection, token, csrf, later):
        return None
    return {"scope": scope, "events": row[0] if scope == "event" else 0,
            "contents": row[1], "jobs": row[2] if scope == "event" else 0}
