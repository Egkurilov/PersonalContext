"""Actual loopback HTTP requests cannot redeem one synthetic pairing code twice."""

import secrets
import socket
import sqlite3
import tempfile
import threading
import time
import unittest
import uuid
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path

import test_loopback_log_canary as log_fixture
import uvicorn
from support_pairing_loopback import ORIGIN, config, post

from personalcontext.app import create_app
from personalcontext.auth.bootstrap_store import issue_bootstrap
from personalcontext.network.loopback.config import loopback_server_config
from personalcontext.storage.initialize import initialize_database


class LoopbackConcurrentPairingTests(unittest.TestCase):
    def test_one_code_is_redeemed_once_over_real_loopback(self):
        with tempfile.TemporaryDirectory() as directory, socket.socket() as listener:
            path = Path(directory) / "context.db"
            initialize_database(path)
            with closing(sqlite3.connect(path)) as connection:
                code = issue_bootstrap(connection, int(time.time()))
                connection.commit()
            listener.bind(("127.0.0.1", 0))
            listener.listen(16)
            port = listener.getsockname()[1]
            app = create_app(path)
            with log_fixture.preserve_logging():
                server = uvicorn.Server(loopback_server_config(app))
                thread = threading.Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
                thread.start()
                try:
                    deadline = time.monotonic() + 30
                    while not server.started and thread.is_alive() and time.monotonic() < deadline:
                        time.sleep(0.02)
                    self.assertTrue(server.started, "Synthetic loopback app did not start")
                    self._exercise(port, code, path)
                finally:
                    server.should_exit = True
                    thread.join(timeout=15)
                self.assertFalse(thread.is_alive(), "Synthetic loopback app did not stop")

    def _exercise(self, port, bootstrap_code, path):
        candidate = secrets.token_urlsafe(18)
        origin = {"Origin": ORIGIN}
        status, _, _ = post(port, "/api/v1/auth/bootstrap", {"code": bootstrap_code, "password": candidate}, origin)
        self.assertEqual(status, 204)
        status, cookie, login = post(port, "/api/v1/auth/login", {"password": candidate}, origin)
        self.assertEqual(status, 200)
        owner = {**origin, "Cookie": cookie.split(";", 1)[0], "X-CSRF-Token": login["csrf"]}
        status, _, result = post(port, "/api/v1/devices/pairing-codes",
                                 {"scopes": "ingest,heartbeat,config"}, owner)
        self.assertEqual(status, 200)
        code = result["code"]
        barrier = threading.Barrier(5, timeout=15)

        def enroll():
            barrier.wait()
            return post(port, "/api/v1/devices/enroll", {"code": code})

        with ThreadPoolExecutor(max_workers=5) as pool:
            futures = [pool.submit(enroll) for _ in range(5)]
            results = [future.result(timeout=30) for future in futures]
        statuses = [item[0] for item in results]
        self.assertEqual(statuses.count(200), 1)
        self.assertEqual(statuses.count(401), 4)
        device = next(item[2] for item in results if item[0] == 200)
        with closing(sqlite3.connect(path)) as connection:
            self.assertEqual(connection.execute("SELECT count(*) FROM devices").fetchone()[0], 1)
            self.assertEqual(connection.execute("SELECT count(*) FROM pairing_codes").fetchone()[0], 0)
        authorization = {"Authorization": "Bearer " + device["token"]}
        heartbeat = "/api/v1/device/heartbeat"
        self.assertEqual(post(port, heartbeat, {"device_id": device["device_id"]}, authorization)[0], 204)
        self.assertEqual(post(port, heartbeat, {"device_id": str(uuid.uuid4())}, authorization)[0], 401)
        status, state = config(port, device, device["device_id"])
        self.assertEqual(status, 200)
        self.assertFalse(state["collection_enabled"])
        self.assertEqual(state["sources"], [])
        self.assertEqual(post(port, f"/api/v1/devices/{device['device_id']}/revoke", {}, owner)[0], 204)
        self.assertEqual(post(port, heartbeat, {"device_id": device["device_id"]}, authorization)[0], 401)
        self.assertEqual(config(port, device, device["device_id"])[0], 401)
