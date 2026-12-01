"""Create a protected temporary profile from synthetic benchmark data only."""

import os
import shutil
import sqlite3
import tempfile
from contextlib import closing, contextmanager
from pathlib import Path

from http_benchmark_setup import synthetic_profile

from personalcontext.ingest.deletion.store_files import _protect


@contextmanager
def frozen_synthetic_profile(live):
    parent = Path(os.environ["LOCALAPPDATA"]).resolve(strict=True)
    with (synthetic_profile(live) as (source, journal, _devices, _sources),
          tempfile.TemporaryDirectory(prefix="pc-frozen-profile-", dir=parent) as directory):
        profile = Path(directory).resolve(strict=True)
        if profile.parent != parent or not profile.name.startswith("pc-frozen-profile-"):
            raise RuntimeError("Invalid synthetic profile")
        app, data = profile / "PersonalContext", profile / "PersonalContext" / "data"
        data.mkdir(parents=True)
        for path in (profile, app, data):
            _protect(path)
        target = data / "deletion"
        shutil.copytree(journal, target, ignore=shutil.ignore_patterns(".lock"))
        _protect(target)
        for path in target.iterdir():
            _protect(path)
        with closing(sqlite3.connect(source)) as origin, closing(sqlite3.connect(data / "context.db")) as copy:
            origin.backup(copy)
            counts = tuple(copy.execute(f"SELECT count(*) FROM {table}").fetchone()[0] for table in ("events", "jobs"))
            if counts != (live, live):
                raise RuntimeError("Synthetic profile counts do not match")
        yield profile
