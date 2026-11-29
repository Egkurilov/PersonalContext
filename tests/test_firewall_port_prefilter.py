"""PowerShell preselection must retain every rule the Python evaluator may use."""

import base64
import json
import subprocess
import sys
import unittest

from personalcontext.network.firewall.port_prefilter import PREFILTER
from personalcontext.network.firewall.ranges import port_match


@unittest.skipUnless(sys.platform == "win32", "Windows PowerShell is required")
class FirewallPortPrefilterTests(unittest.TestCase):
    def test_matches_conservative_python_semantics(self):
        protocols = ["TCP", "tcp", "6", "Any", "256", "unknown", "UDP", "17", "ICMPv4", "ICMPv6", "1", "58", None]
        ports = [["18443"], ["443"], ["18442-18444"], ["1-80"], ["Any"], ["*"], ["RPC"],
                 ["00018443"], ["1-99999"], ["-1"], ["0-65535"], ["18444-18443"], ["１２３"],
                 [], [None], [123], ["443", "RPC"], ["443", "18443"], ["443"] * 65]
        cases = [{"protocol": protocol, "ports": values} for protocol in protocols for values in ports]
        script = PREFILTER + """
$raw=[Console]::In.ReadToEnd()
$cases=ConvertFrom-Json -InputObject $raw
foreach($case in $cases) {
  $filter=[pscustomobject]@{Protocol=$case.protocol;LocalPort=@($case.ports)}
  if(Test-PcPossiblePort $filter 18443) {'1'} else {'0'}
}
"""
        encoded = base64.b64encode(script.encode("utf-16le")).decode("ascii")
        result = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-EncodedCommand", encoded],
                                input=json.dumps(cases).encode("ascii"), capture_output=True, timeout=30, check=True)
        actual = result.stdout.decode("utf-8-sig").splitlines()
        excluded = {"UDP", "17", "ICMPV4", "ICMPV6", "1", "58"}
        expected = ["1" if str(case["protocol"]).upper() not in excluded and
                    port_match(tuple(case["ports"]), 18443)[0] else "0" for case in cases]
        self.assertEqual(len(actual), len(expected))
        for case, observed, needed in zip(cases, actual, expected, strict=True):
            if case["protocol"] is None:
                self.assertEqual(observed, "1")
            else:
                self.assertEqual(observed, needed, case)
