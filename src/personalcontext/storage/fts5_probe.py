"""Check the SQLite FTS5 runtime without opening an application profile."""

import sqlite3
from contextlib import closing


def verify_fts5_runtime() -> bool:
    try:
        with closing(sqlite3.connect(":memory:")) as connection:
            connection.execute("CREATE VIRTUAL TABLE sample USING fts5(body)")
            connection.executemany("INSERT INTO sample(rowid,body) VALUES (?,?)",
                                   [(1, "synthetic alpha"), (2, "synthetic beta")])
            first = connection.execute("SELECT rowid FROM sample WHERE sample MATCH 'alpha'").fetchall()
            connection.execute("UPDATE sample SET body='synthetic gamma' WHERE rowid=1")
            connection.execute("DELETE FROM sample WHERE rowid=2")
            old = connection.execute("SELECT rowid FROM sample WHERE sample MATCH 'alpha OR beta'").fetchall()
            new = connection.execute("SELECT rowid FROM sample WHERE sample MATCH 'gamma'").fetchall()
            return first == [(1,)] and old == [] and new == [(1,)]
    except sqlite3.Error:
        return False
