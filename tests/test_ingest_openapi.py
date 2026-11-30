"""Offline OpenAPI must describe the registered, default-disabled ingest route."""

import json
import unittest
from pathlib import Path

from jsonschema import Draft202012Validator
from pydantic import TypeAdapter

from personalcontext.app import create_app
from personalcontext.contracts.ingest_batch import ImplementedBatch
from personalcontext.contracts.ingest_result import IngestBatchResult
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
