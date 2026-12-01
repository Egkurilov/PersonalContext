"""Exercise the extension pairing worker against an isolated source app and synthetic owner."""

import os
import socket
import sqlite3
import subprocess
import tempfile
import threading
import time
from contextlib import closing
from pathlib import Path

import httpx
import uvicorn

from personalcontext.app import create_app
from personalcontext.auth.bootstrap_store import issue_bootstrap
from personalcontext.storage.initialize import initialize_database

ORIGIN = "http://127.0.0.1:17890"
EXTENSION = "chrome-extension://" + "a" * 32


def main() -> None:
    with tempfile.TemporaryDirectory(prefix="personalcontext-synthetic-pair-") as directory:
        path = Path(directory) / "context.db"
        initialize_database(path)
        with closing(sqlite3.connect(path)) as connection:
            code = issue_bootstrap(connection, int(time.time()))
            connection.commit()
        app = create_app(path)
        assert app.state.ingest_classifier is None
        server = uvicorn.Server(uvicorn.Config(app, log_level="critical", access_log=False, proxy_headers=False, ws="none"))
        listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        listener.bind(("127.0.0.1", 17890))
        listener.listen(32)
        thread = threading.Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
        thread.start()
        try:
            deadline = time.monotonic() + 30
            while not server.started and thread.is_alive() and time.monotonic() < deadline:
                time.sleep(0.05)
            if not server.started:
                raise RuntimeError("Synthetic server failed to start")
            with httpx.Client(base_url=ORIGIN, headers={"Origin": ORIGIN}, trust_env=False, timeout=15) as client:
                candidate = "synthetic test password for pairing"
                response = client.post("/api/v1/auth/bootstrap", json={"code": code, "password": candidate})
                response.raise_for_status()
                login = client.post("/api/v1/auth/login", json={"password": candidate})
                login.raise_for_status()
                issued = client.post("/api/v1/devices/pairing-codes/extension", headers={"X-CSRF-Token": login.json()["csrf"]},
                                     json={"origin": EXTENSION, "scopes": "heartbeat,config"})
                issued.raise_for_status()
                result = subprocess.run(["node", "scripts/synthetic_extension_pairing.mjs"], input=issued.json()["code"],
                                        text=True, capture_output=True, timeout=30, check=False,
                                        creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
                if result.returncode or result.stdout != "Synthetic loopback pairing and heartbeat passed\n":
                    raise RuntimeError("Synthetic pairing integration failed")
            print("Source app: synthetic loopback pairing and heartbeat passed")
        finally:
            server.should_exit = True
            thread.join(timeout=20)
            listener.close()
            if thread.is_alive():
                raise RuntimeError("Synthetic server did not stop")


if __name__ == "__main__":
    main()
