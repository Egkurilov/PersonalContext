"""Explicit writer operations for status reads and their session/clock updates."""

import sqlite3
import time
from typing import TYPE_CHECKING, Literal

from personalcontext.ingest.deletion.gate import DeletionGate
from personalcontext.jobs.status_counts import authorize_and_empty, finish_snapshot

if TYPE_CHECKING:
    from personalcontext.jobs.status_snapshot import StatusSnapshot


def _now() -> int:
    return int(time.time())


def status_authorization(connection: sqlite3.Connection, *, token: object) -> tuple[bool, bool]:
    return authorize_and_empty(connection, token, _now())


def status_completion(connection: sqlite3.Connection, *, token: object, gate: DeletionGate,
                      snapshot: "StatusSnapshot") -> dict[str, int] | Literal["expired"] | None:
    return finish_snapshot(connection, token, _now(), gate, snapshot)
