"""Recheck matched ledger rows immediately before capture commit."""

import sqlite3
from collections.abc import Callable
from datetime import datetime

from personalcontext.ingest.ledger.record import Event


def matches_live(connection: sqlite3.Connection, event: Event, clock: Callable[[], datetime]) -> bool:
    try:
        now = clock()
        if now.tzinfo is None or now.utcoffset() is None:
            return False
        timestamp = now.timestamp()
        rows = connection.execute("SELECT expires_at FROM events WHERE event_id=? OR "
                                  "(source_id=? AND source_event_key=?)",
                                  (event.event_id, event.source_id, event.source_event_key)).fetchall()
        return bool(rows) and all(type(row[0]) is int and row[0] > timestamp for row in rows)
    except (ValueError, TypeError, OverflowError, OSError):
        return False
