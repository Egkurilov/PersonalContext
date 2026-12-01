"""Prepare a new private journal directory after owner authorization."""

import sqlite3
from pathlib import Path
from typing import Literal

from personalcontext.auth.owner_sessions import authorize_mutation
from personalcontext.ingest.deletion.binding import empty_profile
from personalcontext.ingest.deletion.provision.directory import protected_directory
from personalcontext.ingest.deletion.store import initialize_store
from personalcontext.ingest.deletion.store_files import _protect


def preflight(connection: sqlite3.Connection, token: object, csrf: object, now: int) -> Literal["ok", "forbidden", "conflict"]:
    connection.execute("BEGIN IMMEDIATE")
    if not authorize_mutation(connection, token, csrf, now):
        return "forbidden"
    if not empty_profile(connection):
        return "conflict"
    return "ok"


def provision(root: Path) -> None:
    """Never reuse, replace or remove a directory after a partial failure."""
    if not isinstance(root, Path) or not root.is_absolute() or root.name != "deletion":
        raise ValueError("Deletion provisioning unavailable")
    try:
        with protected_directory(root.parent):
            root.mkdir()
            _protect(root)
            initialize_store(root)
    except Exception:  # noqa: BLE001 - do not disclose filesystem details
        raise ValueError("Deletion provisioning unavailable") from None
