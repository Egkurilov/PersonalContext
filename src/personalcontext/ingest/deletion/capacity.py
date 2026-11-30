"""Conservative marker-space reservation for protected ingestion."""

import sqlite3

from personalcontext.ingest.deletion.checkpoint import MAX_RECORDS, Checkpoint
from personalcontext.ingest.deletion.schema_guard import supported_tables


def available_slots(connection: sqlite3.Connection, checkpoint: Checkpoint) -> int:
    """Reserve one marker per stored event and content row under the writer transaction."""
    if (not connection.in_transaction or not isinstance(checkpoint, Checkpoint)
            or connection.execute("SELECT version_num FROM alembic_version").fetchall() != [("0021",)]
            or not supported_tables(connection)):
        raise ValueError("Deletion capacity unavailable")
    events = connection.execute("SELECT count(*) FROM events").fetchone()[0]
    content = connection.execute("SELECT count(*) FROM contents").fetchone()[0]
    if any(type(value) is not int or value < 0 for value in (checkpoint.count, events, content)):
        raise ValueError("Deletion capacity unavailable")
    assert isinstance(events, int) and isinstance(content, int)
    return max(0, MAX_RECORDS - checkpoint.count - events - content)
