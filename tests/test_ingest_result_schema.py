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
        self.assertTrue(validator.is_valid({"results": [], "codes": []}))
        self.assertTrue(validator.is_valid({"results": ["accepted", "duplicate", "conflict", "rejected"],
                                            "codes": [None, None, "identity_conflict", "not_permitted"]}))
        self.assertTrue(validator.is_valid({"results": ["accepted"] * 100, "codes": [None] * 100}))
        for value in ({"results": ["accepted"] * 101, "codes": [None] * 101},
                      {"results": ["unknown"], "codes": [None]}, {"results": ["rejected"], "codes": ["secret"]},
                      {"results": ["accepted"], "codes": [None], "echo": "synthetic"}, {}, []):
            self.assertFalse(validator.is_valid(value))

    def test_result_and_code_alignment_is_semantically_validated(self):
        for value in ({"results": ["accepted"], "codes": []},
                      {"results": ["accepted"], "codes": ["not_permitted"]},
                      {"results": ["conflict"], "codes": ["invalid_event"]},
                      {"results": ["rejected"], "codes": [None]}):
            with self.subTest(value=value), self.assertRaises(ValueError):
                IngestBatchResult.model_validate(value)
