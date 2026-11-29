"""Test the actual PowerShell snapshot flow with synthetic NetSecurity results."""

import base64
import json
import os
import subprocess
import sys
import unittest

from support_firewall_fake_netsecurity import FAKE_NETSECURITY

from personalcontext.network.boundary import PrivateBoundary
from personalcontext.network.firewall.policy import firewall_allows_private_only
from personalcontext.network.firewall.script import SCRIPT
from personalcontext.network.firewall.windows import _parse


@unittest.skipUnless(sys.platform == "win32", "Windows PowerShell is required")
class FirewallSnapshotScriptTests(unittest.TestCase):
    def run_script(self, **overrides):
        env = os.environ.copy()
        env.pop("PC_SYNTHETIC_MISSING", None)
        env.pop("PC_SYNTHETIC_DUPLICATE", None)
        env.update({"PC_FIREWALL_ADDRESS": "192.168.7.2", "PC_FIREWALL_PORT": "18443", **overrides})
        script = FAKE_NETSECURITY + SCRIPT
        encoded = base64.b64encode(script.encode("utf-16le")).decode("ascii")
        return subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-EncodedCommand", encoded],
                              env=env, capture_output=True, timeout=30, check=False)

    def test_only_provably_unrelated_ports_and_protocols_are_skipped(self):
        result = self.run_script()
        self.assertEqual(result.returncode, 0)
        snapshot = json.loads(result.stdout.decode("utf-8-sig"))
        boundary = PrivateBoundary.create("192.168.7.2", "pc.example.test", 18443, ["192.168.7.0/24"])
        profiles, rules = _parse(snapshot, boundary)
        self.assertEqual([rule.ports for rule in rules], [("18443",), ("RPC",)])
        self.assertFalse(firewall_allows_private_only(boundary, r"C:\Synthetic\PersonalContext.exe", profiles, rules))

    def test_missing_or_duplicate_port_filter_fails_closed_even_if_unrelated(self):
        for name in ("PC_SYNTHETIC_MISSING", "PC_SYNTHETIC_DUPLICATE"):
            with self.subTest(name=name):
                self.assertNotEqual(self.run_script(**{name: "1"}).returncode, 0)

    def test_missing_or_invalid_target_port_fails_closed(self):
        for value in ("", "0", "65536", "invalid"):
            with self.subTest(value=value):
                self.assertNotEqual(self.run_script(PC_FIREWALL_PORT=value).returncode, 0)
