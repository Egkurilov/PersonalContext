"""Authenticate checkpoint contents, without establishing which version is latest."""

import hashlib
import hmac
from dataclasses import dataclass, field

MAX_RECORDS = 1_000_000
_DOMAIN = b"PersonalContext/deletion/checkpoint/v1\x00"


@dataclass(frozen=True)
class Checkpoint:
    generation: bytes = field(repr=False)
    count: int
    head: bytes = field(repr=False)
    authenticator: bytes = field(repr=False)


def make_checkpoint(key: bytes, generation: bytes, count: int, head: bytes) -> Checkpoint:
    tag = hmac.digest(key, _DOMAIN + generation + count.to_bytes(8, "big") + head, hashlib.sha256)
    return Checkpoint(generation, count, head, tag)


def verify_checkpoint(key: object, value: object) -> bool:
    if (type(key) is not bytes or len(key) != 32 or not isinstance(value, Checkpoint)
            or type(value.generation) is not bytes or len(value.generation) != 16
            or type(value.count) is not int or not 0 <= value.count <= MAX_RECORDS
            or type(value.head) is not bytes or len(value.head) != 32
            or type(value.authenticator) is not bytes or len(value.authenticator) != 32):
        raise ValueError("Invalid deletion checkpoint")
    expected = make_checkpoint(key, value.generation, value.count, value.head)
    if not hmac.compare_digest(value.authenticator, expected.authenticator):
        raise ValueError("Invalid deletion checkpoint")
    return True
