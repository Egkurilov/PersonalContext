"""Conservative marker-space reservation for protected ingestion."""

import sqlite3

from personalcontext.contracts.ingest_batch import MAX_BATCH_ITEMS
from personalcontext.ingest.deletion.checkpoint import MAX_RECORDS, Checkpoint
from personalcontext.ingest.deletion.schema_guard import supported_tables


def _rowid_span(connection: sqlite3.Connection, table: str) -> int | None:
    # These are fixed application table names, not values supplied by the caller.
    if table not in ("events", "contents"):
        return None
    rows = connection.execute("PRAGMA main.table_list").fetchall()
    tables = [(row[2], row[4]) for row in rows if len(row) >= 5 and row[0] == "main" and row[1] == table]
    if tables != [("table", 0)]:
        return None
    if connection.execute("SELECT 1 FROM sqlite_temp_master WHERE name=? COLLATE NOCASE", (table,)).fetchone() is not None:
        return None
    columns = connection.execute(f"PRAGMA main.table_xinfo('{table}')").fetchall()
    if not columns or any(not isinstance(row[1], str) or row[1].casefold() == "rowid" for row in columns):
        return None
    low = connection.execute(f'SELECT rowid FROM main."{table}" ORDER BY rowid ASC LIMIT 1').fetchone()
    high = connection.execute(f'SELECT rowid FROM main."{table}" ORDER BY rowid DESC LIMIT 1').fetchone()
    if low is None and high is None:
        return 0
    if low is None or high is None or type(low[0]) is not int or type(high[0]) is not int or low[0] > high[0]:
        return None
    return high[0] - low[0] + 1


def available_slots(connection: sqlite3.Connection, checkpoint: Checkpoint, *, required: int = 0) -> int:
    """Return exact slots or prove a requested batch fits using conservative row bounds."""
    if (not connection.in_transaction or not isinstance(checkpoint, Checkpoint)
            or type(checkpoint.count) is not int or checkpoint.count < 0
            or type(required) is not int or not 0 <= required <= MAX_BATCH_ITEMS
            or connection.execute("SELECT version_num FROM alembic_version").fetchall() != [("0021",)]
            or not supported_tables(connection)):
        raise ValueError("Deletion capacity unavailable")
    if required:
        event_bound = _rowid_span(connection, "events")
        content_bound = _rowid_span(connection, "contents")
        if (event_bound is not None and content_bound is not None
                and MAX_RECORDS - checkpoint.count - event_bound - content_bound >= required):
            return required
    events = connection.execute("SELECT count(*) FROM events").fetchone()[0]
    content = connection.execute("SELECT count(*) FROM contents").fetchone()[0]
    if any(type(value) is not int or value < 0 for value in (checkpoint.count, events, content)):
        raise ValueError("Deletion capacity unavailable")
    assert isinstance(events, int) and isinstance(content, int)
    return max(0, MAX_RECORDS - checkpoint.count - events - content)
