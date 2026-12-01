"""Published media schema describes the bounded structural subset."""

import json
import unittest
import uuid
from pathlib import Path

from jsonschema import Draft202012Validator
from pydantic import TypeAdapter
from test_web_active import active_event

from personalcontext.ingest.media.model import MediaPlay


class MediaPlaySchemaTests(unittest.TestCase):
    def test_schema_matches_model_and_excludes_unmeasured_or_extra_payload(self):
        schema = json.loads(Path("schemas/media-play.v1.schema.json").read_text(encoding="utf-8"))
        expected = TypeAdapter(MediaPlay).json_schema()
        expected["$schema"] = "https://json-schema.org/draft/2020-12/schema"
        self.assertEqual(schema, expected)
        Draft202012Validator.check_schema(schema)
        validator = Draft202012Validator(schema)
        active = active_event(str(uuid.uuid4()), str(uuid.uuid4()))
        event = active | {"kind": "media_play", "payload": active["payload"] | {"media_id": None, "author": None}}
        self.assertTrue(validator.is_valid(event))
        for invalid in (event | {"duration_ms": None}, event | {"duration_ms": 0},
                        event | {"quality": "estimated"}, event | {"ended_at": None},
                        event | {"payload": event["payload"] | {"subtitle": "synthetic"}}):
            self.assertFalse(validator.is_valid(invalid))
        self.assertTrue(validator.is_valid(event | {"duration_ms": 999}))
        with self.assertRaises(ValueError):
            MediaPlay.model_validate(event | {"duration_ms": 999})
