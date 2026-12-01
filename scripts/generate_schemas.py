import json
from pathlib import Path

from pydantic import TypeAdapter

from personalcontext.contracts.event_common import (
    EventId,
    EventKind,
    EventQuality,
    EventTiming,
)
from personalcontext.contracts.event_temporal import EventTemporal
from personalcontext.contracts.health import HealthResponse, ReadinessResponse
from personalcontext.contracts.ingest_batch import ImplementedBatch
from personalcontext.contracts.ingest_result import IngestBatchResult
from personalcontext.ingest.active.model import WebActive
from personalcontext.ingest.media.model import MediaPlay
from personalcontext.ingest.visit.model import WebVisit
from personalcontext.ingest.windows.model import AppActive
from personalcontext.ingest.windows.state import WindowsState


def main() -> None:
    root = Path(__file__).resolve().parent.parent / "schemas"
    root.mkdir(exist_ok=True)
    contracts = (
        ("health", HealthResponse), ("readiness", ReadinessResponse),
        ("event-id", EventId), ("event-kind", EventKind),
        ("event-quality", EventQuality), ("event-timing", EventTiming),
        ("event-temporal", EventTemporal),
        ("web-visit", WebVisit),
        ("web-active", WebActive),
        ("media-play", MediaPlay),
        ("app-active", AppActive),
        ("windows-state", WindowsState),
        ("implemented-ingest-batch", ImplementedBatch),
        ("ingest-result", IngestBatchResult),
    )
    for name, contract in contracts:
        schema = TypeAdapter(contract).json_schema()
        schema["$schema"] = "https://json-schema.org/draft/2020-12/schema"
        indent = None if name in ("web-visit", "web-active", "media-play", "app-active", "windows-state", "implemented-ingest-batch") else 2
        (root / f"{name}.v1.schema.json").write_text(json.dumps(schema, indent=indent, ensure_ascii=False) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
