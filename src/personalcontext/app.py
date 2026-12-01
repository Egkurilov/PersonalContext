import asyncio
import threading
from collections.abc import AsyncIterator
from contextlib import AsyncExitStack, asynccontextmanager
from functools import partial
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from personalcontext.api.lifecycle.shutdown import shutdown_app
from personalcontext.api.routing.registry import register_routes
from personalcontext.audit.retention import AuditHousekeeping
from personalcontext.auth.owner_bootstrap import OwnerBootstrap
from personalcontext.auth.owner_login import OwnerLogin
from personalcontext.auth.password_executor import PasswordExecutor
from personalcontext.contracts.health import HealthResponse, ReadinessResponse
from personalcontext.demo.seed import DemoResponse, seed_demo
from personalcontext.ingest.deletion.automatic import run_automatic_expiry
from personalcontext.ingest.deletion.binding import reconcile_bound
from personalcontext.ingest.deletion.clock_recovery.lifecycle import stop_scheduler
from personalcontext.ingest.deletion.confirm.tokens import ConfirmationTokens
from personalcontext.jobs.maintenance import PeriodicMaintenance
from personalcontext.jobs.scheduler import Scheduler
from personalcontext.network.listener.fail_closed import failure_callback
from personalcontext.network.listener.manager import PrivateListener
from personalcontext.network.middleware import restrict_requests
from personalcontext.network.protocols.websocket import RejectWebSockets
from personalcontext.privacy.runtime.latch import CaptureLatch
from personalcontext.storage.initialize import initialize_database
from personalcontext.windows.session_guard.desktop import input_desktop_is_default
from personalcontext.windows.session_guard.session import current_session_unlocked


def create_app(database_path: Path, web_root: Path | None = None, *, demo: bool = False,
               deletion_root: Path | None = None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        app.state.deletion_fresh_profile = not database_path.exists()
        initialize_database(database_path)
        app.state.capture_latch = CaptureLatch()
        if demo:
            app.state.demo_response = seed_demo(database_path)
        fail_closed = failure_callback(app, app.state.capture_latch)
        scheduler = Scheduler(database_path, {}, on_storage_failure=fail_closed, capture_latch=app.state.capture_latch)
        startup = AsyncExitStack()
        startup.push_async_callback(scheduler.stop)
        try:
            scheduler.maintenance = PeriodicMaintenance(partial(run_automatic_expiry, scheduler.writer,
                root=deletion_root or database_path.parent / "deletion", latch=app.state.capture_latch), interval=60, retry_interval=1)
            executor = PasswordExecutor()
            startup.push_async_callback(executor.close)
            audit_housekeeping = AuditHousekeeping(scheduler.writer, on_failure=fail_closed)
            startup.push_async_callback(audit_housekeeping.stop)
            await scheduler.writer.start()
            await scheduler.writer.submit(partial(reconcile_bound, root=deletion_root or database_path.parent / "deletion"))
            await scheduler.start()
            await audit_housekeeping.start()
            app.state.owner_login = await OwnerLogin.create(scheduler.writer, executor)
            app.state.owner_bootstrap = OwnerBootstrap(scheduler.writer, executor)
            app.state.scheduler = scheduler
            app.state.private_listener = PrivateListener(app, scheduler.writer, app.state.private_tls_dir)
            app.state.audit_housekeeping = audit_housekeeping
            app.state.loop = asyncio.get_running_loop()
            app.state.ready = True
        except BaseException:
            await startup.aclose()
            raise
        startup.pop_all()
        try:
            yield
        finally:
            await shutdown_app(app, audit_housekeeping, executor, partial(stop_scheduler, app, scheduler))

    app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.state.private_tls_dir = database_path.parent / "tls"
    app.state.deletion_root = deletion_root or database_path.parent / "deletion"
    app.state.ingest_classifier = None  # No production classifier or collector is registered.
    app.state.deletion_confirmations = ConfirmationTokens()
    app.state.ingest_admission = threading.BoundedSemaphore(16)
    app.state.windows_session_guard = current_session_unlocked  # Available to a future adapter; never called on startup.
    app.state.windows_desktop_guard = input_desktop_is_default  # Dormant additional prerequisite, not capture authorization.
    app.state.deletion_provision_lock = asyncio.Lock()
    register_routes(app)
    app.add_middleware(RejectWebSockets)
    app.middleware("http")(restrict_requests)

    @app.get("/healthz")
    async def health() -> HealthResponse:
        return HealthResponse(status="ok")

    @app.get("/readyz", response_model=None)
    async def ready() -> ReadinessResponse | JSONResponse:
        if (not getattr(app.state, "ready", False) or app.state.scheduler.stopping.is_set() or app.state.scheduler.task.done()
                or app.state.audit_housekeeping.task.done()):
            return JSONResponse(ReadinessResponse(status="unavailable").model_dump(), status_code=503)
        return ReadinessResponse(status="ready")

    if demo:
        @app.get("/api/v1/demo")
        async def demo_data() -> DemoResponse:
            return DemoResponse.model_validate(app.state.demo_response)

    if web_root is not None:
        app.mount("/assets", StaticFiles(directory=web_root / "assets"), name="assets")

        async def index() -> FileResponse:
            return FileResponse(web_root / "index.html")

        ui_paths = (
            "/", "/overview", "/interests", "/timeline", "/knowledge", "/projects",
            "/projects/{project_id}", "/projects/{project_id}/resume", "/search", "/assistant",
            "/sources", "/settings/privacy", "/settings/resources", "/insights", "/recommendations",
            "/memory", "/goals", "/research", "/research/radar", "/pilot/summary",
        )
        for path in ui_paths:
            app.add_api_route(path, index, methods=["GET"], include_in_schema=False)

    return app
