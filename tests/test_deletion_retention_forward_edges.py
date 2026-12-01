"""Clock guard boundaries and corrupted anchors fail closed."""

import sqlite3
import unittest
from contextlib import closing
from unittest.mock import patch

from personalcontext.ingest.deletion.retention_clock import observe_retention_time

MONO = "personalcontext.ingest.deletion.retention_clock._monotonic_seconds"


class ForwardClockEdgesTests(unittest.TestCase):
    def test_five_second_tolerance_is_bounded(self):
        with closing(sqlite3.connect(":memory:")) as connection:
            connection.execute("CREATE TABLE app_metadata(key TEXT PRIMARY KEY,value TEXT NOT NULL)")
            with patch(MONO, side_effect=[1000, 1001, 1001]):
                observe_retention_time(connection, 2000)
                observe_retention_time(connection, 2006)
                with self.assertRaises(ValueError):
                    observe_retention_time(connection, 2007)
            row = connection.execute("SELECT value FROM app_metadata WHERE key='retention.clock.v1'").fetchone()
            self.assertEqual(row, ("2006",))

    def test_corrupt_anchor_is_rejected_without_updating_watermark(self):
        with closing(sqlite3.connect(":memory:")) as connection:
            connection.execute("CREATE TABLE app_metadata(key TEXT PRIMARY KEY,value TEXT NOT NULL)")
            with patch(MONO, return_value=1000):
                observe_retention_time(connection, 2000)
            connection.execute("UPDATE app_metadata SET value='invalid' WHERE key='retention.anchor.wall.v1'")
            connection.commit()
            with patch(MONO, return_value=1001), self.assertRaises(ValueError):
                observe_retention_time(connection, 2001)
            row = connection.execute("SELECT value FROM app_metadata WHERE key='retention.clock.v1'").fetchone()
            self.assertEqual(row, ("2000",))
