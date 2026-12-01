"""A protected checkpoint survives a process restart and rejects substitution."""

import secrets
import subprocess
import sys
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

from personalcontext.ingest.deletion.chain_vault import new_protected_chain
from personalcontext.ingest.deletion.checkpoint_vault import (
    open_checkpoint,
    seal_checkpoint,
)
from personalcontext.ingest.deletion.key_vault import create_key
from personalcontext.network.tls_vault import seal_passphrase

_READER = """
import pathlib, sys
from personalcontext.ingest.deletion.checkpoint_vault import open_checkpoint
checkpoint = open_checkpoint(sys.stdin.buffer.read(), pathlib.Path(sys.argv[1]).read_bytes())
print(checkpoint.count)
"""


@unittest.skipUnless(sys.platform == "win32", "Windows user-bound DPAPI is required")
class DeletionCheckpointDpapiTests(unittest.TestCase):
    def test_restart_roundtrip_and_wrong_key(self):
        protected = create_key()
        _, checkpoint = new_protected_chain(protected)
        sealed = seal_checkpoint(protected, checkpoint)
        self.assertEqual(open_checkpoint(protected, sealed), checkpoint)
        with self.assertRaises(ValueError):
            open_checkpoint(create_key(), sealed)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "synthetic-anchor"
            path.write_bytes(sealed)
            process = subprocess.run([sys.executable, "-c", _READER, str(path)], input=protected,
                                     capture_output=True, timeout=10, check=False)
            self.assertEqual((process.returncode, process.stdout.strip()), (0, b"0"))

    def test_corruption_and_unrelated_dpapi_purpose_fail_closed(self):
        protected = create_key()
        _, checkpoint = new_protected_chain(protected)
        sealed = seal_checkpoint(protected, checkpoint)
        corrupt = bytearray(sealed)
        corrupt[len(corrupt) // 2] ^= 1
        for value in (None, b"", b"x" * 8193, bytes(corrupt), seal_passphrase(secrets.token_bytes(32))):
            with self.subTest(kind=type(value).__name__), self.assertRaises(ValueError):
                open_checkpoint(protected, value)
        with self.assertRaises(ValueError):
            seal_checkpoint(protected, replace(checkpoint, head=secrets.token_bytes(32)))
