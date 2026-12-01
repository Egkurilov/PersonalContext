"""Generate the offline contract for the currently implemented ingest route."""

import json
from pathlib import Path

from pydantic import TypeAdapter

from personalcontext.app import create_app
from personalcontext.contracts.ingest_batch import ImplementedBatch
from personalcontext.contracts.ingest_result import IngestBatchResult


def build_document():
    app = create_app(Path("unused.db"))
    route = app.openapi()["paths"]["/api/v1/ingest/batch"]["post"]
    batch = TypeAdapter(ImplementedBatch).json_schema(ref_template="#/components/schemas/{model}")
    definitions = batch.pop("$defs")
    definitions["ImplementedBatch"] = batch
    definitions["IngestBatchResult"] = TypeAdapter(IngestBatchResult).json_schema()
    definitions["Error"] = {"oneOf": [
        {"type": "object", "properties": {"error": {"type": "string"}}, "required": ["error"]},
        {"type": "object", "properties": {"detail": {"type": "string"}}, "required": ["detail"]},
    ]}
    route["description"] = (
        "Currently disabled unless a trusted classifier is installed in process. "
        "The request schema describes structurally valid items; malformed items may be rejected individually. "
        "An accepted result is returned only after commit. A body over 1 MiB is rejected; "
        "an incomplete body exceeding the 30-second read deadline receives 408. "
        "Consent, device binding, privacy filtering and deletion checks are not expressible by this schema."
    )
    route["security"] = [{"deviceBearer": []}]
    route["parameters"] = [{"name": "X-Device-Id", "in": "header", "required": True,
                            "schema": {"type": "string", "format": "uuid", "minLength": 36, "maxLength": 36,
                                       "pattern": "^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$"}}]
    route["requestBody"] = {"required": True, "content": {"application/json": {
        "schema": {"$ref": "#/components/schemas/ImplementedBatch"}}}}
    error = {"description": "Request rejected or ingest unavailable; no input is echoed.", "content": {
        "application/json": {"schema": {"$ref": "#/components/schemas/Error"}}}}
    route["responses"] = {"200": {"description": "Ordered per-item results after processing.", "content": {
        "application/json": {"schema": {"$ref": "#/components/schemas/IngestBatchResult"}}}},
        **{str(code): error for code in (400, 401, 403, 408, 413, 503)}}
    route["responses"]["503"] = {**error, "description": "Unavailable; overload may be retried after the indicated delay.",
        "headers": {"Retry-After": {"description": "Seconds to wait when rejected before request or writer admission.",
                                    "schema": {"type": "integer", "minimum": 1}}}}
    return {"openapi": "3.1.0", "info": {"title": "PersonalContext ingest subset", "version": "1"},
            "paths": {"/api/v1/ingest/batch": {"post": route}}, "components": {
                "securitySchemes": {"deviceBearer": {"type": "http", "scheme": "bearer"}},
                "schemas": definitions}}


def main():
    destination = Path(__file__).resolve().parents[1] / "schemas/ingest-openapi.v1.json"
    destination.write_text(json.dumps(build_document(), ensure_ascii=False, separators=(",", ":")) + "\n",
                           encoding="utf-8")


if __name__ == "__main__":
    main()
