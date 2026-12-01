"""Apply owner filters before exposing an event to a trusted classifier."""

from urllib.parse import urlsplit

from personalcontext.ingest.active.model import WebActive
from personalcontext.ingest.media.model import MediaPlay
from personalcontext.ingest.visit.model import WebVisit
from personalcontext.ingest.windows.model import AppActive
from personalcontext.ingest.windows.state import WindowsState
from personalcontext.privacy.filters.rules import FilterRules
from personalcontext.privacy.sanitizer.app import sanitize_app
from personalcontext.privacy.sanitizer.rules import SanitizerContext
from personalcontext.privacy.sanitizer.web import sanitize_web


def sanitize_candidate(event: WebVisit | WebActive | MediaPlay | AppActive | WindowsState, rules: FilterRules) -> dict[str, object] | None:
    context = SanitizerContext(rules.allowed_domains, rules.denied_domains, rules.allowed_apps, rules.denied_apps,
                               private=False, sensitivity="ordinary")
    if isinstance(event, WindowsState):
        payload: dict[str, object] = {}
    elif isinstance(event, AppActive):
        safe_app = sanitize_app({"app": event.payload.app, "title": event.payload.title}, context)
        if safe_app is None:
            return None
        payload = {"app": safe_app.app, "title": safe_app.title}
    else:
        safe_web = sanitize_web({"url": event.payload.url, "title": event.payload.title}, context)
        if safe_web is None or urlsplit(safe_web.url).hostname != event.payload.domain:
            return None
        payload = {"domain": event.payload.domain, "url": safe_web.url, "title": safe_web.title}
        if isinstance(event, (WebActive, MediaPlay)):
            payload["foreground"] = True
        if isinstance(event, MediaPlay):
            payload.update(media_id=event.payload.media_id, author=event.payload.author)
    return event.model_dump(mode="json", exclude={"payload"}) | {"payload": payload}
