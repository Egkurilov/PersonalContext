"""Synthetic smoke controls; never include credential values in failures."""

import json
import socket
import sqlite3
from contextlib import closing


def emit_control():
    with socket.create_connection(("127.0.0.1", 17890), timeout=5) as invalid:
        invalid.sendall(b"not an HTTP request\r\n\r\n")
        invalid.recv(1024)


def read_audit(database):
    with closing(sqlite3.connect(database)) as connection:
        rows = connection.execute("SELECT * FROM security_audit").fetchall()
    return json.dumps(rows, ensure_ascii=False).encode("utf-8")


def collect_session(cookies, canaries):
    values = [cookie.value for cookie in cookies if cookie.name == "pc_session"]
    if len(values) != 1 or not isinstance(values[0], str) or len(values[0]) < 12:
        raise AssertionError("Synthetic session cookie missing")
    canaries.append(values[0])


def verify_canaries(logs, audit, secrets):
    if logs.count(b"Invalid HTTP request received") < 2:
        raise AssertionError("Diagnostic capture controls missing")
    if not secrets or any(not isinstance(value, str) or len(value) < 12 for value in secrets):
        raise AssertionError("Synthetic canary set invalid")
    if any(value.encode("utf-8") in output for value in secrets for output in (logs, audit)):
        raise AssertionError("Synthetic credential appeared in diagnostics or audit")
