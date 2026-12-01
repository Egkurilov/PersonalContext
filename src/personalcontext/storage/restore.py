import argparse
import sqlite3
from contextlib import closing
from pathlib import Path

from personalcontext.storage.restore_journal import reconciled_snapshot
from personalcontext.storage.restore_publish import publish_snapshot
from personalcontext.storage.restore_security import reset_restored_access


def restore_backup(backup: Path, destination: Path) -> None:
    import win32crypt

    description, data = win32crypt.CryptUnprotectData(backup.read_bytes(), None, None, None, 1)
    if description != "PersonalContext SQLite backup":
        raise ValueError("Invalid backup description")
    with closing(sqlite3.connect(":memory:")) as snapshot:
        snapshot.deserialize(data)
        if snapshot.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise sqlite3.DatabaseError("Backup integrity check failed")
        reset_restored_access(snapshot)
        with reconciled_snapshot(snapshot) as check_expiry:
            snapshot.commit()
            if snapshot.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                raise sqlite3.DatabaseError("Restored snapshot integrity check failed")
            data = snapshot.serialize()
            publish_snapshot(destination, data, before_publish=check_expiry)


def main() -> None:
    parser = argparse.ArgumentParser(description="Restore a user-bound DPAPI backup to a new file")
    parser.add_argument("backup", type=Path)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    restore_backup(args.backup, args.destination)


if __name__ == "__main__":
    main()
