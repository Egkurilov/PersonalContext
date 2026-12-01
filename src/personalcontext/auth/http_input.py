"""Bounded, secret-safe parsing for authentication requests."""

import json
import math

from fastapi import Request


def _unique_pairs(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate key")
        result[key] = value
    return result


def _finite_float(value: str) -> float:
    number = float(value)
    if not math.isfinite(number):
        raise ValueError("Non-finite number")
    return number


def _invalid_constant(value: str) -> None:
    raise ValueError("Invalid JSON constant")


async def read_json(request: Request, limit: int = 4096) -> dict[str, object] | None:
    content_types = request.headers.getlist("content-type")
    if len(content_types) != 1 or content_types[0].split(";", 1)[0].strip().lower() != "application/json":
        return None
    body = bytearray()
    async for part in request.stream():
        if len(body) + len(part) > limit:
            raise OverflowError("Request too large")
        body.extend(part)
    try:
        value = json.loads(body.decode("utf-8"), object_pairs_hook=_unique_pairs,
                           parse_constant=_invalid_constant, parse_float=_finite_float)
    except (ValueError, UnicodeError, RecursionError):
        return None
    if not isinstance(value, dict):
        return None
    return value


async def read_object(request: Request, fields: set[str]) -> dict[str, str] | None:
    value = await read_json(request)
    if value is None or value.keys() != fields:
        return None
    if any(not isinstance(item, str) or len(item) > 1024 for item in value.values()):
        return None
    return {key: item for key, item in value.items() if isinstance(item, str)}
