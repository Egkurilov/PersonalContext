"""Protect authenticated checkpoint bytes with Windows user-bound DPAPI."""

from personalcontext.ingest.deletion.checkpoint import Checkpoint, verify_checkpoint
from personalcontext.ingest.deletion.key_vault import _open_key

_MAGIC = b"PCAC\x01"
_LENGTH = len(_MAGIC) + 16 + 8 + 32 + 32
_PURPOSE = b"PersonalContext deletion checkpoint v1"
_DESCRIPTION = "PersonalContext deletion checkpoint v1"


def seal_checkpoint(protected_key: object, checkpoint: object) -> bytes:
    """Protect a checkpoint authenticated with the matching deletion key."""
    try:
        import win32crypt

        verify_checkpoint(_open_key(protected_key), checkpoint)
        assert isinstance(checkpoint, Checkpoint)
        plain = (_MAGIC + checkpoint.generation + checkpoint.count.to_bytes(8, "big")
                 + checkpoint.head + checkpoint.authenticator)
        sealed = win32crypt.CryptProtectData(plain, _DESCRIPTION, _PURPOSE, None, None, 1)
        if type(sealed) is not bytes or not 1 <= len(sealed) <= 8192:
            raise ValueError("Invalid checkpoint")
        return sealed
    except Exception:  # noqa: BLE001 - avoid revealing protected data or platform errors
        raise ValueError("Deletion checkpoint unavailable") from None


def open_checkpoint(protected_key: object, sealed: object) -> Checkpoint:
    if type(sealed) is not bytes or not 1 <= len(sealed) <= 8192:
        raise ValueError("Deletion checkpoint unavailable")
    try:
        import win32crypt

        description, plain = win32crypt.CryptUnprotectData(sealed, _PURPOSE, None, None, 1)
        if description != _DESCRIPTION or type(plain) is not bytes or len(plain) != _LENGTH or not plain.startswith(_MAGIC):
            raise ValueError("Invalid checkpoint")
        offset = len(_MAGIC)
        checkpoint = Checkpoint(plain[offset:offset + 16], int.from_bytes(plain[offset + 16:offset + 24], "big"),
                                plain[offset + 24:offset + 56], plain[offset + 56:offset + 88])
        verify_checkpoint(_open_key(protected_key), checkpoint)
        return checkpoint
    except Exception:  # noqa: BLE001 - avoid revealing protected data or platform errors
        raise ValueError("Deletion checkpoint unavailable") from None
