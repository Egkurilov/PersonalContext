"""Synthetic device credentials remain bound over an actual loopback socket."""

import secrets
import socket
import sqlite3
import tempfile
import threading
import time
import unittest
from contextlib import closing
from pathlib import Path

import test_loopback_log_canary as log_fixture
import uvicorn
from support_pairing_loopback import ORIGIN, config, post

from personalcontext.app import create_app
from personalcontext.auth.bootstrap_store import issue_bootstrap
from personalcontext.network.loopback.config import loopback_server_config
from personalcontext.storage.initialize import initialize_database


class LoopbackCrossDeviceTests(unittest.TestCase):
    def test_two_devices_cannot_use_each_others_credentials(self):
        with tempfile.TemporaryDirectory() as directory, socket.socket() as listener:
            path = Path(directory) / "context.db"
            initialize_database(path)
            with closing(sqlite3.connect(path)) as connection:
                code = issue_bootstrap(connection, int(time.time()))
                connection.commit()
            listener.bind(("127.0.0.1", 0))
            listener.listen(16)
            port = listener.getsockname()[1]
            with log_fixture.preserve_logging():
                server = uvicorn.Server(loopback_server_config(create_app(path)))
                thread = threading.Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
                thread.start()
                try:
                    deadline = time.monotonic() + 30
                    while not server.started and thread.is_alive() and time.monotonic() < deadline:
                        time.sleep(0.02)
                    self.assertTrue(server.started, "Synthetic loopback app did not start")
                    self._exercise(port, code)
                finally:
                    server.should_exit = True
                    thread.join(timeout=15)
                self.assertFalse(thread.is_alive(), "Synthetic loopback app did not stop")

    def _exercise(self, port, bootstrap_code):
        candidate = secrets.token_urlsafe(18)
        origin = {"Origin": ORIGIN}
        status, _, _ = post(port, "/api/v1/auth/bootstrap", {"code": bootstrap_code, "password": candidate}, origin)
        self.assertEqual(status, 204)
        status, cookie, login = post(port, "/api/v1/auth/login", {"password": candidate}, origin)
        self.assertEqual(status, 200)
        owner = {**origin, "Cookie": cookie.split(";", 1)[0], "X-CSRF-Token": login["csrf"]}
        devices = []
        for _ in range(2):
            status, _, issued = post(port, "/api/v1/devices/pairing-codes", {"scopes": "heartbeat,config"}, owner)
            self.assertEqual(status, 200)
            status, _, device = post(port, "/api/v1/devices/enroll", {"code": issued["code"]})
            self.assertEqual(status, 200)
            devices.append(device)
        first, second = devices
        first_auth = {"Authorization": "Bearer " + first["token"]}
        second_auth = {"Authorization": "Bearer " + second["token"]}
        heartbeat = "/api/v1/device/heartbeat"
        self.assertEqual(post(port, heartbeat, {"device_id": first["device_id"]}, first_auth)[0], 204)
        self.assertEqual(post(port, heartbeat, {"device_id": second["device_id"]}, first_auth)[0], 401)
        self.assertEqual(config(port, first, second["device_id"])[0], 401)
        self.assertEqual(post(port, heartbeat, {"device_id": second["device_id"]}, second_auth)[0], 204)
        self.assertEqual(post(port, f"/api/v1/devices/{first['device_id']}/revoke", {}, owner)[0], 204)
        self.assertEqual(post(port, heartbeat, {"device_id": first["device_id"]}, first_auth)[0], 401)
        self.assertEqual(post(port, heartbeat, {"device_id": second["device_id"]}, second_auth)[0], 204)
        status, state = config(port, second, second["device_id"])
        self.assertEqual(status, 200)
        self.assertFalse(state["collection_enabled"])
