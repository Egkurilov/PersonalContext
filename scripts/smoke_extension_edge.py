"""Synthetic unpacked Edge extension against a disposable local source app."""

import base64
import hashlib
import json
import os
import shutil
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
from synthetic_edge_revoke import run_edge, run_self

from personalcontext.app import create_app
from personalcontext.auth.bootstrap_store import issue_bootstrap
from personalcontext.storage.initialize import initialize_database

EDGE = Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe")
OPENSSL = Path(r"C:\Program Files\Git\usr\bin\openssl.exe")
ORIGIN = "http://127.0.0.1:17890"


def prepare_extension(root: Path) -> tuple[Path, str]:
    key = root / "synthetic.pem"
    flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    subprocess.run([str(OPENSSL), "genpkey", "-algorithm", "RSA", "-pkeyopt", "rsa_keygen_bits:2048",
                    "-out", str(key)], check=True, capture_output=True, creationflags=flags)
    public = subprocess.run([str(OPENSSL), "pkey", "-in", str(key), "-pubout", "-outform", "DER"],
                            check=True, capture_output=True, creationflags=flags).stdout
    digest = hashlib.sha256(public).digest()[:16]
    extension_id = "".join(chr(ord("a") + nibble) for byte in digest for nibble in (byte >> 4, byte & 15))
    extension = root / "extension"
    shutil.copytree("extensions/browser", extension)
    manifest = extension / "manifest.json"
    data = json.loads(manifest.read_text(encoding="utf-8"))
    data["key"] = base64.b64encode(public).decode("ascii")
    manifest.write_text(json.dumps(data), encoding="utf-8")
    return extension, extension_id


def main() -> None:
    if not EDGE.is_file() or not OPENSSL.is_file():
        raise RuntimeError("Installed Edge and OpenSSL are required")
    with tempfile.TemporaryDirectory(prefix="personalcontext-edge-synthetic-") as temporary:
        root = Path(temporary)
        extension, extension_id = prepare_extension(root)
        path = root / "context.db"
        initialize_database(path)
        with closing(sqlite3.connect(path)) as connection:
            code = issue_bootstrap(connection, int(time.time()))
            connection.commit()
        app = create_app(path)
        assert app.state.ingest_classifier is None
        app.state.synthetic_revoke_faults = 0

        @app.middleware("http")
        async def simulate_lost_revoke_response(request, call_next):
            response = await call_next(request)
            if request.url.path == "/api/v1/device/revoke" and response.status_code == 204 and app.state.synthetic_revoke_faults == 0:
                app.state.synthetic_revoke_faults += 1
                response.status_code = 503
            return response

        server = uvicorn.Server(uvicorn.Config(app, log_level="critical", access_log=False, proxy_headers=False, ws="none"))
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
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
                    client.post("/api/v1/auth/bootstrap", json={"code": code, "password": candidate}).raise_for_status()
                    login = client.post("/api/v1/auth/login", json={"password": candidate})
                    login.raise_for_status()
                    issued = client.post("/api/v1/devices/pairing-codes/extension", headers={"X-CSRF-Token": login.json()["csrf"]},
                                         json={"origin": "chrome-extension://" + extension_id, "scopes": "heartbeat,config"})
                    issued.raise_for_status()
                    test = {"executable": str(EDGE), "extension": str(extension), "profile": str(root / "profile"),
                            "extensionId": extension_id, "code": issued.json()["code"]}
                    run_edge(test, client, login.json()["csrf"])
                    issued = client.post("/api/v1/devices/pairing-codes/extension", headers={"X-CSRF-Token": login.json()["csrf"]},
                                         json={"origin": "chrome-extension://" + extension_id, "scopes": "heartbeat,config"})
                    issued.raise_for_status()
                    run_self(test | {"profile": str(root / "profile-self"), "code": issued.json()["code"], "mode": "self"}, client)
                    if app.state.synthetic_revoke_faults != 1:
                        raise RuntimeError("Synthetic revoke response fault was not exercised")
                print("Synthetic Edge extension pairing and heartbeat passed")
            finally:
                server.should_exit = True
                thread.join(timeout=20)
                if thread.is_alive():
                    raise RuntimeError("Synthetic server did not stop")


if __name__ == "__main__":
    main()
