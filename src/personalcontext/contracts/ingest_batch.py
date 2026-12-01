"""Structural contract for currently implemented internal ingest event kinds."""

from typing import Annotated

from pydantic import Field

from personalcontext.ingest.active.model import WebActive
from personalcontext.ingest.media.model import MediaPlay
from personalcontext.ingest.visit.model import WebVisit
from personalcontext.ingest.windows.model import AppActive
from personalcontext.ingest.windows.state import WindowsState

MAX_BATCH_ITEMS = 100
ImplementedEvent = Annotated[WebVisit | WebActive | MediaPlay | AppActive | WindowsState, Field(discriminator="kind")]
ImplementedBatch = Annotated[list[ImplementedEvent], Field(max_length=MAX_BATCH_ITEMS)]
