"""Bounded owner-authorized count snapshot; never deletes ledger records."""

import sqlite3
import time
from dataclasses import dataclass
from typing import Literal, TypedDict

from personalcontext.auth.owner_sessions import authorize_mutation
from personalcontext.ingest.deletion.binding import _BINDING, _GENERATION
from personalcontext.ingest.deletion.preview.fingerprint import fingerprint
from personalcontext.ingest.deletion.schema_guard import supported_tables
from personalcontext.privacy.runtime.latch import CaptureLatch
from personalcontext.privacy.runtime.read_guard import read_current

Scope = Literal["event", "content"]


class Preview(TypedDict):
    scope: Scope
    events: int
    contents: int
    jobs: int


def _now() -> int:
    return int(time.time())


@dataclass(frozen=True, repr=False)
class PreviewSnapshot:
    value: Preview
    observed_at: int
    expires_at: int | None
    epoch: int
    binding: str | None
    identity: tuple[str, str] | None
    fingerprint: bytes | None = None

    def current(self, latch: CaptureLatch) -> bool:
        now = _now()
        return (read_current(latch, self.epoch) and type(now) is int and now >= self.observed_at
                and (self.expires_at is None or now < self.expires_at) and read_current(latch, self.epoch))


def snapshot(connection: sqlite3.Connection, *, token: object, csrf: object, event_id: str,
             scope: Scope, latch: CaptureLatch, epoch: int) -> PreviewSnapshot | None:
    if not read_current(latch, epoch):
        raise RuntimeError("Preview unavailable")
    connection.execute("BEGIN IMMEDIATE")
    now = _now()
    if not authorize_mutation(connection, token, csrf, now):
        return None
    if connection.execute("SELECT version_num FROM alembic_version").fetchall() != [("0021",)] or not supported_tables(connection):
        raise ValueError("Preview unavailable")
    row = connection.execute(
        "SELECT e.expires_at,c.expires_at,c.event_id IS NOT NULL,j.idempotency_key IS NOT NULL,e.source_id,e.source_event_key "
        "FROM events e LEFT JOIN contents c ON c.event_id=e.event_id "
        "LEFT JOIN jobs j ON j.idempotency_key=e.job_key WHERE e.event_id=?", (event_id,),
    ).fetchone()
    if row is None and connection.execute("SELECT 1 FROM contents WHERE event_id=?", (event_id,)).fetchone() is not None:
        raise RuntimeError("Preview unavailable")
    binding_row = connection.execute("SELECT value FROM app_metadata WHERE key=?", (_BINDING,)).fetchone()
    binding = binding_row[0] if binding_row is not None else None
    if ((binding is None and row is not None) or (binding is not None and
            (not isinstance(binding, str) or _GENERATION.fullmatch(binding) is None))):
        raise RuntimeError("Preview unavailable")
    if row is not None and (not isinstance(row[4], str) or not isinstance(row[5], str)):
        raise RuntimeError("Preview unavailable")
    version = fingerprint(connection, event_id)
    if (row is None) != (version is None):
        raise RuntimeError("Preview unavailable")
    later = _now()
    if not read_current(latch, epoch):
        raise RuntimeError("Preview unavailable")
    if later < now or not authorize_mutation(connection, token, csrf, later):
        return None
    if row is not None and (type(row[0]) is not int or row[0] <= later
            or (row[2] and (type(row[1]) is not int or row[1] <= later))):
        raise RuntimeError("Preview unavailable")
    value: Preview = {"scope": scope, "events": int(row is not None and scope == "event"),
                      "contents": int(row is not None and row[2]), "jobs": int(row is not None and scope == "event" and row[3])}
    expiry = min(row[0], row[1]) if row is not None and row[2] else row[0] if row is not None else None
    return PreviewSnapshot(value, later, expiry, epoch, binding, (row[4], row[5]) if row is not None else None, version)
