"""The bundled SQLite capability probe uses only an in-memory synthetic index."""

import sqlite3
import unittest
from unittest.mock import patch

from personalcontext.storage.fts5_probe import verify_fts5_runtime


class Fts5RuntimeTests(unittest.TestCase):
    def test_create_index_insert_search_update_and_delete(self):
        self.assertTrue(verify_fts5_runtime())

    def test_sqlite_failure_fails_closed(self):
        with patch("personalcontext.storage.fts5_probe.sqlite3.connect", side_effect=sqlite3.OperationalError):
            self.assertFalse(verify_fts5_runtime())

    def test_denied_fts5_creation_fails_closed(self):
        connection = sqlite3.connect(":memory:")
        connection.set_authorizer(lambda action, *_args: sqlite3.SQLITE_DENY
                                  if action == sqlite3.SQLITE_CREATE_VTABLE else sqlite3.SQLITE_OK)
        with patch("personalcontext.storage.fts5_probe.sqlite3.connect", return_value=connection):
            self.assertFalse(verify_fts5_runtime())
