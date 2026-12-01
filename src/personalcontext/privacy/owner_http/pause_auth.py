"""Authenticate a stop request without waiting behind the single writer."""

import asyncio
import sqlite3
import time
from contextlib import closing
from pathlib import Path

from fastapi import Request

from personalcontext.auth.owner_snapshot import authorize_snapshot


def _check(path: Path, token: object, csrf: object) -> bool:
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=1)) as connection:
        connection.execute("BEGIN")
        return authorize_snapshot(connection, token, csrf, int(time.time()))


async def authorize_pause(request: Request) -> bool:
    token = request.cookies.get("pc_session")
    csrf = request.headers.get("x-csrf-token")
    try:
        return await asyncio.to_thread(_check, request.app.state.scheduler.writer.path, token, csrf)
    except sqlite3.Error:
        request.app.state.capture_latch.pause()
        raise
