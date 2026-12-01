"""Concurrent synthetic enrollment requests must consume one pairing code once."""

import sqlite3
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing

import test_device_http as fixture


class ConcurrentPairingHttpTests(unittest.TestCase):
    setUp = fixture.DeviceHttpTests.setUp
    tearDown = fixture.DeviceHttpTests.tearDown

    def test_one_code_creates_one_device_under_concurrent_requests(self):
        owner = {**self.headers, "X-CSRF-Token": self.csrf}
        response = self.client.post("/api/v1/devices/pairing-codes", headers=owner,
                                    json={"scopes": "ingest,heartbeat,config"})
        self.assertEqual(response.status_code, 200)
        code = response.json()["code"]
        barrier = threading.Barrier(5, timeout=10)

        def enroll():
            barrier.wait()
            return self.client.post("/api/v1/devices/enroll", json={"code": code}).status_code

        with ThreadPoolExecutor(max_workers=5) as pool:
            futures = [pool.submit(enroll) for _ in range(5)]
            statuses = [future.result(timeout=20) for future in futures]
        self.assertEqual(statuses.count(200), 1)
        self.assertEqual(statuses.count(401), 4)
        with closing(sqlite3.connect(self.path)) as connection:
            self.assertEqual(connection.execute("SELECT count(*) FROM devices").fetchone()[0], 1)
            self.assertEqual(connection.execute("SELECT count(*) FROM pairing_codes").fetchone()[0], 0)
