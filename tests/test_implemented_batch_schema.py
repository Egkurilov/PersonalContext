"""Batch schema is structural and covers only implemented internal kinds."""

import json
import unittest
import uuid
from pathlib import Path

from jsonschema import Draft202012Validator, FormatChecker
from pydantic import TypeAdapter
from test_web_active import active_event
from test_web_visit_ledger import synthetic_event
from test_windows_active import windows_event

from personalcontext.contracts.ingest_batch import MAX_BATCH_ITEMS, ImplementedBatch


class ImplementedBatchSchemaTests(unittest.TestCase):
    def test_generated_schema_union_and_bounds(self):
        path = Path(__file__).resolve().parent.parent / "schemas/implemented-ingest-batch.v1.schema.json"
        schema = json.loads(path.read_text(encoding="utf-8"))
        expected = TypeAdapter(ImplementedBatch).json_schema()
        expected["$schema"] = "https://json-schema.org/draft/2020-12/schema"
        self.assertEqual(schema, expected)
        Draft202012Validator.check_schema(schema)
        validator = Draft202012Validator(schema, format_checker=FormatChecker())
        device, source = str(uuid.uuid4()), str(uuid.uuid4())
        visit, active, app = synthetic_event(device, source), active_event(device, source), windows_event(device, source)
        state = app | {"kind": "idle", "payload": {}}
        media = active | {"kind": "media_play", "payload": active["payload"] | {"media_id": None, "author": None}}
        self.assertTrue(validator.is_valid([visit, active, media, app, state, state | {"kind": "lock"}]))
        self.assertTrue(validator.is_valid([visit] * MAX_BATCH_ITEMS))
        self.assertFalse(validator.is_valid([visit] * (MAX_BATCH_ITEMS + 1)))
        self.assertFalse(validator.is_valid([visit | {"kind": "note"}]))
        self.assertFalse(validator.is_valid([visit | {"payload": visit["payload"] | {"form": "synthetic"}}]))
        self.assertFalse(validator.is_valid({"events": [visit]}))

    def test_structural_schema_is_not_semantic_validation(self):
        device, source = str(uuid.uuid4()), str(uuid.uuid4())
        event = active_event(device, source) | {"duration_ms": 999}
        schema = TypeAdapter(ImplementedBatch).json_schema()
        self.assertTrue(Draft202012Validator(schema).is_valid([event]))
        with self.assertRaises(ValueError):
            TypeAdapter(ImplementedBatch).validate_python([event])
