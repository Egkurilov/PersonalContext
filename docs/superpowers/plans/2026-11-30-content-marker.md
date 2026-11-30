# Content Deletion Marker Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a tested internal content-only marker to the existing protected deletion journal without enabling text ingestion.

**Architecture:** Derive content identities from validated event/source identities with new domain-separated HMACs. Keep the existing authenticated journal record format; whole-event markers block content, while content-only markers do not block metadata events. The marker is a prerequisite, not a content lifecycle or UI.

**Tech Stack:** Python 3.12, HMAC-SHA256, SQLite-independent journal, Windows DPAPI/NTFS, unittest.

---

### Task 1: Separate identities and preserve the journal format

**Files:**
- Create: `src/personalcontext/ingest/deletion/content_marker.py`
- Modify: `src/personalcontext/ingest/deletion/store.py`
- Create: `src/personalcontext/ingest/deletion/content_store.py`
- Test: `tests/test_content_marker.py`, `tests/test_content_marker_store.py`, `tests/test_content_marker_reconcile.py`

- [x] **Step 1: Verify scope separation.** Add assertions using fixed synthetic identities:

```python
key = bytes(range(32))
event = "00000000-0000-4000-8000-000000000001"
source = "00000000-0000-4000-8000-000000000002"
content = content_marker(key, event, source, "synthetic-key")
whole = deletion_marker(key, event, source, "synthetic-key")
assert not matches_marker(content, key, event, source, "synthetic-key")
assert blocks_content(content, key, event, source, "synthetic-key")
assert blocks_content(whole, key, event, source, "synthetic-key")
```

- [x] **Step 2: Run the tests before implementation.** Run `.venv/Scripts/python -m pytest -q tests/test_content_marker.py tests/test_content_marker_store.py`; expect failure because the new modules do not exist.

- [x] **Step 3: Implement content marker identities.** The marker uses the same integrity format as the existing journal:

```python
event, source = _identity_macs(key, event_id, source_id, source_key)
content_event = hmac.digest(key, b"PersonalContext/deletion/content-event/v1\x00" + event, "sha256")
content_source = hmac.digest(key, b"PersonalContext/deletion/content-source/v1\x00" + source, "sha256")
integrity = hmac.digest(key, _MARKER_DOMAIN + content_event + content_source, "sha256")
return DeletionMarker(content_event, content_source, integrity)
```

`blocks_content` verifies the marker and compares both event and source identities against both content-only and full-event candidates.

- [x] **Step 4: Append through the protected journal.** The caller must verify the database binding under its coordination locks; the append verifies the supplied generation inside the journal lock:

```python
if not isinstance(expected_generation, str) or re.fullmatch(r"[0-9a-f]{32}", expected_generation) is None:
    raise ValueError("Invalid generation")
with protected_store(root):
    protected, _, _, checkpoint = _load_locked(root, expected_generation=expected_generation)
    marker = content_marker(_open_key(protected), event_id, source_id, source_key)
    return _append_verified_marker(root, protected, checkpoint, marker)
```

`_append_verified_marker` keeps the existing flush-before-checkpoint order, and the public wrapper converts failures to the generic `ValueError("Deletion storage unavailable")`.

- [x] **Step 5: Verify real synthetic storage.** On Windows, initialize a protected temporary journal, append both marker kinds, reopen it, and verify scope separation and checkpoint count; rerun deletion chain/recovery tests and Ruff.

- [x] **Step 6: Record limitations.** Document that no content table, text ingestion, independent content expiry, restore reconciliation, or user-facing delete is enabled by this packet. Keep the broader content lifecycle incomplete until those paths are implemented and reviewed.
