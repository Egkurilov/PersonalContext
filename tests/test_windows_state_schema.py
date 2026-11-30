"""Structural schema never allows payload fields for Windows state events."""

import json
import unittest
import uuid
from pathlib import Path

from jsonschema import Draft202012Validator
from pydantic import TypeAdapter
from test_windows_active import windows_event

from personalcontext.ingest.windows.state import WindowsState


class WindowsStateSchemaTests(unittest.TestCase):
    def test_generated_schema_and_payload_boundary(self):
        root = Path(__file__).resolve().parent.parent / "schemas"
        schema = json.loads((root / "windows-state.v1.schema.json").read_text(encoding="utf-8"))
        expected = TypeAdapter(WindowsState).json_schema()
        expected["$schema"] = "https://json-schema.org/draft/2020-12/schema"
        self.assertEqual(schema, expected)
        Draft202012Validator.check_schema(schema)
        validator = Draft202012Validator(schema)
        event = windows_event(str(uuid.uuid4()), str(uuid.uuid4())) | {"kind": "idle", "payload": {}}
        for kind in ("idle", "lock"):
            self.assertTrue(validator.is_valid(event | {"kind": kind}))
        self.assertFalse(validator.is_valid(event | {"payload": {"title": "synthetic"}}))
        self.assertFalse(validator.is_valid(event | {"granularity": "point"}))
        point = event | {"kind": "lock", "granularity": "point", "ended_at": None, "duration_ms": None}
        self.assertTrue(validator.is_valid(point))
        self.assertEqual(WindowsState.model_validate(point).granularity, "point")
        for invalid in (point | {"kind": "idle"}, point | {"duration_ms": 0},
                        point | {"ended_at": point["started_at"]}):
            self.assertFalse(validator.is_valid(invalid))
            with self.assertRaises(ValueError):
                WindowsState.model_validate(invalid)
        self.assertFalse(validator.is_valid(event | {"provenance": event["provenance"] | {"collector": "browser"}}))
        self.assertTrue(validator.is_valid(event | {"duration_ms": 999}))
        with self.assertRaises(ValueError):
            WindowsState.model_validate(event | {"duration_ms": 999})
