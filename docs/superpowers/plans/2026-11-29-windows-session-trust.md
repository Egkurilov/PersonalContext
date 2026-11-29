# Windows Session Trust Guard Implementation Plan

**Goal:** Provide a fail-closed native Windows session-state check as one prerequisite for a future trusted adapter, without collecting activity.

**Architecture:** Query the current process session using documented Win32 WTS APIs, require an active and unlocked session and matching process session ID, and return only a boolean. Free the native buffer on every path; unsupported Windows versions, malformed structures and API failures deny. The guard is not a classifier, is not wired to ingestion or a collector, and is not sufficient to establish privacy of any foreground window.

**Tech Stack:** Python 3.12 ctypes and Win32 WTS APIs; synthetic in-memory native buffers and fakes in deterministic unittest, no new dependencies.

**Evidence and boundaries:** Windows 11 x64 only. WTS may return account/session fields, but the guard reads only session ID, connection state and lock flag, never logs or persists the buffer, and frees it. Tests must not query the real desktop or capture activity. Browser incognito, foreground identity, sensitivity, sleep/idle, race-free recheck and real platform acceptance remain separate work.

- [x] Add failing tests for buffer size, unsupported versions, lock/unknown/disconnected session, mismatched identity, API failures and buffer cleanup.
- [x] Implement the native guard as an internal callable and ensure application startup does not invoke it. Windows synthetic tests passed; Ubuntu validation is tracked in CI.
- [x] Document integration limitations and run relevant tests and static checks. CI is tracked in the PR; no real activity is queried.
