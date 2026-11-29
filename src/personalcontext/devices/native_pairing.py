"""Issue an owner-authenticated pairing code for the native user session."""

import asyncio
import time
from dataclasses import dataclass, field
from typing import Literal

from personalcontext.auth.owner_login import LoginResult, OwnerLogin
from personalcontext.devices.extension_origin import valid_origin
from personalcontext.devices.native_pairing_cleanup import discard_native
from personalcontext.devices.pairing import issue_pairing
from personalcontext.jobs.writer import Writer


@dataclass(frozen=True)
class NativePairingResult:
    status: Literal["ok", "invalid", "limited", "unavailable"]
    code: str | None = field(default=None, repr=False)


async def _discard(writer: Writer, token: object, code: object = None) -> None:
    try:
        await writer.submit(lambda connection: discard_native(connection, token, code))
    except Exception:  # noqa: BLE001,S110 - no credentials or storage details in diagnostics
        pass


async def _authenticate(login: OwnerLogin, writer: Writer, password: str) -> LoginResult:
    task = asyncio.create_task(login.authenticate(password))
    try:
        return await asyncio.shield(task)
    except asyncio.CancelledError:
        try:
            result = await task
            if result.session is not None:
                await _discard(writer, result.session.token)
        except Exception:  # noqa: BLE001,S110 - best effort on an unavailable writer
            pass
        raise


async def issue_local_pairing(login: OwnerLogin, writer: Writer, password: str, mask: object,
                              origin: object = None) -> NativePairingResult:
    if type(mask) is not int or not 1 <= mask <= 7 or (origin is not None and not valid_origin(origin)):
        return NativePairingResult("invalid")
    try:
        authenticated = await _authenticate(login, writer, password)
    except Exception:  # noqa: BLE001 - no exception or password details in native UI
        return NativePairingResult("unavailable")
    finally:
        password = ""
    if authenticated.status != "ok" or authenticated.session is None:
        return NativePairingResult(authenticated.status if authenticated.status != "ok" else "unavailable")
    session = authenticated.session
    task = asyncio.create_task(writer.submit(lambda connection: issue_pairing(
        connection, session.token, session.csrf, mask, int(time.time()), origin)))
    try:
        code = await asyncio.shield(task)
    except asyncio.CancelledError:
        try:
            code = await task
            await _discard(writer, session.token, code)
        except Exception:  # noqa: BLE001 - writer failure already fails closed
            await _discard(writer, session.token)
        raise
    except Exception:  # noqa: BLE001 - suppress storage and credential details
        code = None
    logout_task = asyncio.create_task(login.logout(session.token, session.csrf))
    try:
        logged_out = await asyncio.shield(logout_task)
    except asyncio.CancelledError:
        try:
            await logout_task
        except Exception:  # noqa: BLE001,S110 - continue cleanup if logout failed
            pass
        await _discard(writer, session.token, code)
        raise
    except Exception:  # noqa: BLE001 - do not release code if logout is unconfirmed
        logged_out = False
    if not logged_out:
        await _discard(writer, session.token, code)
    return NativePairingResult("ok", code) if code is not None and logged_out else NativePairingResult("unavailable")
