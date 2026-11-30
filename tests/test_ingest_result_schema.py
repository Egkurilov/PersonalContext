"""The published response contract matches the current bounded HTTP result."""

import json
import unittest
from pathlib import Path

from jsonschema import Draft202012Validator
from pydantic import TypeAdapter

from personalcontext.contracts.ingest_result import IngestBatchResult


class IngestResultSchemaTests(unittest.TestCase):
    def test_schema_and_bounds(self):
        path = Path(__file__).resolve().parent.parent / "schemas/ingest-result.v1.schema.json"
        schema = json.loads(path.read_text(encoding="utf-8"))
        expected = TypeAdapter(IngestBatchResult).json_schema()
        expected["$schema"] = "https://json-schema.org/draft/2020-12/schema"
        self.assertEqual(schema, expected)
        Draft202012Validator.check_schema(schema)
        validator = Draft202012Validator(schema)
        self.assertTrue(validator.is_valid({"results": []}))
        self.assertTrue(validator.is_valid({"results": ["accepted", "duplicate", "conflict", "rejected"]}))
        self.assertTrue(validator.is_valid({"results": ["accepted"] * 100}))
        for value in ({"results": ["accepted"] * 101}, {"results": ["unknown"]},
                      {"results": ["accepted"], "echo": "synthetic"}, {}, []):
            self.assertFalse(validator.is_valid(value))
