"""Register the application's explicit HTTP route sets."""

from fastapi import FastAPI

from personalcontext.audit.http_routes import router as audit_router
from personalcontext.auth.http_routes import router as auth_router
from personalcontext.auth.rotation_http import router as rotation_router
from personalcontext.devices.device_http import router as device_access_router
from personalcontext.devices.extension_http import router as extension_router
from personalcontext.devices.http_routes import router as device_router
from personalcontext.ingest.deletion.capacity_status.http import (
    router as capacity_status_router,
)
from personalcontext.ingest.deletion.clock_recovery.http import (
    router as clock_recovery_router,
)
from personalcontext.ingest.deletion.clock_recovery.lifecycle import (
    initialize as initialize_clock_recovery,
)
from personalcontext.ingest.deletion.confirm.http import (
    router as deletion_confirm_router,
)
from personalcontext.ingest.deletion.preview.http import (
    router as deletion_preview_router,
)
from personalcontext.ingest.deletion.provision.http import (
    router as deletion_provision_router,
)
from personalcontext.ingest.deletion.retention_status import (
    router as retention_status_router,
)
from personalcontext.ingest.transport.confirm_http import router as confirm_router
from personalcontext.ingest.transport.http import router as ingest_router
from personalcontext.jobs.status_http import router as jobs_status_router
from personalcontext.mcp_auth.http import router as mcp_auth_router
from personalcontext.network.firewall.http import router as firewall_router
from personalcontext.network.listener.http import router as listener_router
from personalcontext.network.settings_http import router as private_settings_router
from personalcontext.privacy.filters.http import router as filters_router
from personalcontext.privacy.http_routes import router as privacy_router
from personalcontext.privacy.preview_routes import router as preview_router
from personalcontext.sources.config_http import router as config_router
from personalcontext.sources.http_routes import router as sources_router


def register_routes(app: FastAPI) -> None:
    initialize_clock_recovery(app)
    for router in (auth_router, rotation_router, audit_router, mcp_auth_router, device_router, device_access_router,
                   extension_router, privacy_router, filters_router, preview_router, config_router, sources_router,
                   private_settings_router, firewall_router, listener_router, jobs_status_router, deletion_provision_router, capacity_status_router,
                   retention_status_router, clock_recovery_router, deletion_preview_router, deletion_confirm_router,
                   ingest_router, confirm_router):
        app.include_router(router)
