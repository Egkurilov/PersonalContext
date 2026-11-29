"""Publish a complete restored SQLite snapshot without replacing a target."""

import os
import uuid
from pathlib import Path

from personalcontext.ingest.deletion.provision.directory import protected_directory
from personalcontext.ingest.deletion.store_files import _protect


def publish_snapshot(destination: Path, data: bytes) -> None:
    """Use a private same-volume file and an atomic, non-replacing NTFS link."""
    if not isinstance(destination, Path) or type(data) is not bytes or not data or not destination.name:
        raise ValueError("Invalid restore destination")
    destination = destination.absolute()
    with protected_directory(destination.parent) as parent:
        target = parent / destination.name
        temporary = parent / (".restore-" + uuid.uuid4().hex + ".tmp")
        created = False
        try:
            with temporary.open("xb") as output:
                created = True
                _protect(temporary)
                output.write(data)
                output.flush()
                os.fsync(output.fileno())
            os.link(temporary, target)
        finally:
            if created:
                temporary.unlink(missing_ok=True)
