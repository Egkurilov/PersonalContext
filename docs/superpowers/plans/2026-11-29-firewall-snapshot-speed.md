# Firewall Snapshot Speed Implementation Plan

**Goal:** Complete the private-listener firewall assessment within its existing timeout on hosts with many unrelated inbound rules, without accepting an unsafe rule.

**Architecture:** Read port filters for every active inbound allow rule, fail closed for missing or duplicate filter identities, and preselect only rules whose protocol and local port could apply. Unknown protocols or port expressions remain in the full analysis. Read the remaining filters only for selected rules and retain the existing Python firewall evaluator. The target port is supplied as a validated process-local environment variable.

**Tech Stack:** Python 3.12, Windows PowerShell NetSecurity, unittest, existing Windows firewall policy evaluator.

### Task 1: Conservative port preselection

**Files:** `src/personalcontext/network/firewall/port_prefilter.py`, `src/personalcontext/network/firewall/script.py`, `src/personalcontext/network/firewall/windows.py`, `tests/test_firewall_port_prefilter.py`, `docs/security/pc-002-network-boundaries.md`.

- [x] Compare PowerShell preselection against the Python protocol and port evaluator on synthetic exact, range, wildcard, malformed, unknown and UDP/ICMP selectors; verify missing inputs are retained.
- [x] Fetch all port filters first, reject missing/duplicate mappings and retrieve other filters only for the conservative selected subset. Keep existing timeout and fail-closed policy evaluation.
- [x] Run firewall and network tests, Ruff and MyPy; on this computer compare old and new read-only firewall assessments without exposing rules or addresses, and document remaining device and firewall proof.
