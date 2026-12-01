"""Offline OpenAPI must describe the registered, default-disabled ingest route."""

import json
import unittest
from pathlib import Path

from jsonschema import Draft202012Validator, FormatChecker
from pydantic import TypeAdapter

from personalcontext.app import create_app
from personalcontext.contracts.ingest_batch import ImplementedBatch
from personalcontext.contracts.ingest_confirmation import IngestConfirmation
from personalcontext.contracts.ingest_result import IngestBatchResult
from personalcontext.devices.scopes import valid_device_id
from scripts.generate_ingest_openapi import build_document


class IngestOpenApiTests(unittest.TestCase):
    def test_document_matches_registered_route_and_current_models(self):
        document = build_document()
        stored = json.loads(Path("schemas/ingest-openapi.v1.json").read_text(encoding="utf-8"))
        self.assertEqual(document, stored)
        self.assertEqual(document["openapi"], "3.1.0")
        self.assertIsNone(create_app(Path("unused.db")).state.ingest_classifier)
        route = document["paths"]["/api/v1/ingest/batch"]["post"]
        self.assertTrue(route["requestBody"]["required"])
        self.assertEqual(route["security"], [{"deviceBearer": []}])
        self.assertIn("X-Device-Id", [p["name"] for p in route["parameters"] if p["required"]])
        self.assertEqual(set(route["responses"]), {"200", "400", "401", "403", "408", "413", "503"})
        retry = route["responses"]["503"]["headers"]["Retry-After"]
        self.assertEqual(retry["schema"], {"type": "integer", "minimum": 1})
        self.assertNotEqual(retry.get("required"), True)
        schemas = document["components"]["schemas"]
        expected = TypeAdapter(ImplementedBatch).json_schema(ref_template="#/components/schemas/{model}")
        definitions = expected.pop("$defs")
        self.assertEqual(schemas["ImplementedBatch"], expected)
        for name, value in definitions.items():
            self.assertEqual(schemas[name], value)
            Draft202012Validator.check_schema(value)
        self.assertEqual(schemas["IngestBatchResult"], TypeAdapter(IngestBatchResult).json_schema())
        confirm = document["paths"]["/api/v1/ingest/confirm"]["post"]
        self.assertEqual(confirm["security"], route["security"])
        self.assertEqual(confirm["requestBody"], route["requestBody"])
        self.assertEqual(confirm["responses"]["200"]["content"]["application/json"]["schema"],
                         {"$ref": "#/components/schemas/IngestConfirmation"})
        self.assertEqual(schemas["IngestConfirmation"], TypeAdapter(IngestConfirmation).json_schema())

    def test_confirmation_model_rejects_non_boolean_and_oversized_results(self):
        self.assertEqual(IngestConfirmation.model_validate({"confirmed": [True, False]}).confirmed, [True, False])
        for value in ({"confirmed": [1]}, {"confirmed": [True] * 101}, {"confirmed": [True], "echo": "synthetic"}):
            with self.subTest(value=value), self.assertRaises(ValueError):
                IngestConfirmation.model_validate(value)

    def test_schemas_reference_only_declared_components(self):
        document = build_document()
        names = document["components"]["schemas"]

        def walk(value):
            if isinstance(value, dict):
                for key, item in value.items():
                    if key == "$ref":
                        prefix = "#/components/schemas/"
                        self.assertTrue(item.startswith(prefix))
                        self.assertIn(item.removeprefix(prefix), names)
                    walk(item)
            elif isinstance(value, list):
                for item in value:
                    walk(item)

        walk(document)

    def test_device_header_schema_matches_runtime_uuid_policy(self):
        route = build_document()["paths"]["/api/v1/ingest/batch"]["post"]
        header = next(item for item in route["parameters"] if item["name"] == "X-Device-Id")
        validator = Draft202012Validator(header["schema"], format_checker=FormatChecker())
        examples = [
            "00000000-0000-4000-8000-00000000000a",
            "00000000-0000-1000-8000-00000000000a",
            "00000000-0000-4000-7000-00000000000a",
            "00000000-0000-4000-8000-00000000000A",
            "00000000-0000-4000-8000-00000000000a\n",
            "0000000000004000800000000000000a",
            "not-a-uuid",
        ]
        for value in examples:
            with self.subTest(value=value):
                self.assertEqual(validator.is_valid(value), valid_device_id(value))
