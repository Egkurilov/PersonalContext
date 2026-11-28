"""The Windows event schema is structural; privacy and interval checks are runtime guards."""

import json
import unittest
import uuid
from pathlib import Path

from jsonschema import Draft202012Validator, FormatChecker
from pydantic import ValidationError
from test_windows_active import windows_event

from personalcontext.ingest.windows.model import AppActive


class WindowsActiveSchemaTests(unittest.TestCase):
    def test_schema_and_runtime_rules(self):
        schema = json.loads((Path(__file__).resolve().parent.parent / "schemas/app-active.v1.schema.json").read_text(encoding="utf-8"))
        expected = AppActive.model_json_schema()
        expected["$schema"] = "https://json-schema.org/draft/2020-12/schema"
        self.assertEqual(schema, expected)
        Draft202012Validator.check_schema(schema)
        validator = Draft202012Validator(schema, format_checker=FormatChecker())
        event = windows_event(str(uuid.uuid4()), str(uuid.uuid4()))
        self.assertTrue(validator.is_valid(event))
        self.assertFalse(validator.is_valid(event | {"payload": {"app": "reader.exe", "input": "synthetic"}}))
        unknown = AppActive.model_validate(event | {"duration_ms": None, "ended_at": None})
        self.assertIsNone(unknown.duration_ms)
        self.assertIsNone(unknown.ended_at)
        with self.assertRaises(ValidationError):
            AppActive.model_validate(event | {"duration_ms": 999})
